from __future__ import annotations

from enum import Enum
from typing import List, Optional, Set, Tuple

from ..core.agent import BaseAgent
from ..core.types import Performative, Permission, Role, Topic
from ..domain.geometry import Point, manhattan
from ..domain.tasks import TaskDescriptor


class Phase(str, Enum):
    IDLE = "idle"
    TO_PICKUP = "to_pickup"
    TO_DROPOFF = "to_dropoff"
    WAIT_CHARGE = "wait_charge"
    TO_CHARGER = "to_charger"
    CHARGING = "charging"
    BROKEN = "broken"


_MOVING = (Phase.TO_PICKUP, Phase.TO_DROPOFF, Phase.TO_CHARGER)


class Robot(BaseAgent):
    role = Role.ROBOT

    def __init__(self, agent_id, env, pos: Point, battery: float, speed: int,
                 capacity: float, dispatcher_id: str, charger_manager_id: str,
                 hb_offset: int = 0) -> None:
        super().__init__(agent_id, env)
        self.pos, self.battery, self.speed, self.capacity = pos, battery, speed, capacity
        self.dispatcher_id, self.charger_manager_id = dispatcher_id, charger_manager_id
        self.queue: List[TaskDescriptor] = []
        self.current: Optional[TaskDescriptor] = None
        self.phase = Phase.IDLE
        self.station: Optional[Tuple[str, Point]] = None
        self.charge_requested_at: Optional[int] = None
        # смещение нужно, чтобы heartbeat разных роботов не шли в один тик
        self._last_hb = hb_offset - env.cfg.heartbeat_period
        # метрики
        self.completed_ids: List[str] = []   # выполненные заявки (для сверки)
        self.cancelled_ids: Set[str] = set()   # задачи, снятые диспетчером
        self.busy_ticks = 0
        self.charge_ticks = 0
        self.wait_charge_ticks = 0
        self.distance = 0
        self.tasks_done = 0

    @property
    def state(self) -> str:
        return self.phase.value

    # ============================ сообщения ============================
    def on_message(self, msg) -> None:
        if self.phase == Phase.BROKEN:
            return
        now, topic = self.env.now, msg.topic
        if topic in (Topic.TASK_ASSIGN, Topic.TASK_AWARD):
            task = msg.content["task"]
            reason = self.try_accept(task, now)
            if reason is not None:
                self.send(msg.sender, Performative.REFUSE, Topic.TASK_DECLINE,
                          {"task_id": task.task_id, "reason": reason}, conv=task.task_id)
        elif topic == Topic.TASK_CANCEL:
            self._on_cancel(msg.content["task_id"], now)
        elif topic == Topic.CHARGE_GRANT:
            self._on_grant(msg)
        elif topic == Topic.CHARGE_REVOKE:
            if self.phase in (Phase.TO_CHARGER, Phase.CHARGING):
                self.phase, self.station = Phase.IDLE, None
        elif not self.env.allocation.robot_on_message(self, msg, now):
            self.env.tracer.log("unhandled", agent=self.id, topic=topic)

    def try_accept(self, task: TaskDescriptor, now: int) -> Optional[str]:
        """None = задача принята, иначе причина отказа (правило R3)."""
        if not self.require(Permission.EXECUTE_TASK):
            return "no_permission"
        if self.env.cfg.assign_ack and task.task_id in self.completed_ids:
            return None               # повтор уже выполненной заявки: молча игнорируем
        already = (self.current is not None and self.current.task_id == task.task_id) \
            or any(q.task_id == task.task_id for q in self.queue)
        if already:
            return None                      # повторное назначение той же задачи
        if task.weight > self.capacity:
            return "overweight"
        if len(self.queue) + (1 if self.current else 0) >= self.env.cfg.max_queue:
            return "queue_full"
        self.cancelled_ids.discard(task.task_id)
        self.queue.append(task)
        self.env.world.on_assigned(task.task_id, self.id, now)
        return None

    def _on_cancel(self, tid: str, now: int) -> None:
        """Снять задачу: из очереди или с пути к точке погрузки.
        Если груз уже взят (TO_DROPOFF), довозим: отмена опоздала."""
        if not self.env.cfg.task_cancel:
            return
        self.cancelled_ids.add(tid)
        before = len(self.queue)
        self.queue = [q for q in self.queue if q.task_id != tid]
        removed = len(self.queue) < before
        if self.current is not None and self.current.task_id == tid \
                and self.phase == Phase.TO_PICKUP:
            self.current, self.phase = None, Phase.IDLE
            removed = True
        self.env.tracer.log("task_cancelled", agent=self.id, task=tid,
                            removed=removed)

    def _on_grant(self, msg) -> None:
        c = msg.content
        if self.phase == Phase.WAIT_CHARGE:
            self.station = (c["station_id"], tuple(c["pos"]))
            self.phase = Phase.CHARGING if self.pos == self.station[1] else Phase.TO_CHARGER
        elif self.station is not None and self.phase in (Phase.TO_CHARGER, Phase.CHARGING):
            pass                             # дубликат выдачи слота
        else:                                # устаревший grant: сразу вернуть слот
            self.send(self.charger_manager_id, Performative.INFORM, Topic.CHARGE_RELEASE,
                      {"station_id": c["station_id"]})

    # ============================ оценки ============================
    def _backlog(self, now: int):
        """Возвращает (время освобождения, позиция после очереди, суммарный путь)."""
        cfg = self.env.cfg
        t, pos, dist = float(now), self.pos, 0
        if self.phase == Phase.CHARGING:
            t += max(0.0, cfg.charge_target - self.battery) / cfg.charge_rate
        elif self.phase in (Phase.WAIT_CHARGE, Phase.TO_CHARGER):
            t += 5 + max(0.0, cfg.charge_target - self.battery) / cfg.charge_rate
        if self.current is not None:
            c = self.current
            if self.phase == Phase.TO_PICKUP:
                t += self.eta(pos, c.pickup, self.speed) + self.eta(c.pickup, c.dropoff, self.speed)
                dist += manhattan(pos, c.pickup) + c.distance
            else:
                t += self.eta(pos, c.dropoff, self.speed)
                dist += manhattan(pos, c.dropoff)
            pos = c.dropoff
        for q in self.queue:
            t += self.eta(pos, q.pickup, self.speed) + self.eta(q.pickup, q.dropoff, self.speed)
            dist += manhattan(pos, q.pickup) + q.distance
            pos = q.dropoff
        return t, pos, dist

    def estimate_completion(self, task: TaskDescriptor, now: int) -> Optional[float]:
        """Собственная (точная) оценка времени завершения задачи. None = не могу взять."""
        cfg = self.env.cfg
        if self.phase == Phase.BROKEN or task.weight > self.capacity:
            return None
        if len(self.queue) + (1 if self.current else 0) >= cfg.max_queue:
            return None
        t, pos, dist = self._backlog(now)
        finish = t + self.eta(pos, task.pickup, self.speed) \
            + self.eta(task.pickup, task.dropoff, self.speed)
        need = (dist + manhattan(pos, task.pickup) + task.distance) * cfg.consume_per_cell
        charging_now = self.phase in (Phase.CHARGING, Phase.WAIT_CHARGE, Phase.TO_CHARGER)
        battery = cfg.charge_target if charging_now else self.battery
        deficit = need + cfg.battery_reserve - battery
        if deficit > 0:                      # потребуется дозарядка
            finish += deficit / cfg.charge_rate + 5
        return finish

    # ============================== цикл ==============================
    def act(self, now: int) -> None:
        if self.phase == Phase.BROKEN:
            return
        cfg = self.env.cfg
        self.env.allocation.robot_on_tick(self, now)
        if self.current is not None:
            self.busy_ticks += 1
        if self.phase == Phase.IDLE:
            self._decide(now)
        if self.phase in _MOVING:
            self._advance(now)
        elif self.phase == Phase.CHARGING:
            self._charge()
        elif self.phase == Phase.WAIT_CHARGE:
            self.wait_charge_ticks += 1
            if now - (self.charge_requested_at or 0) >= cfg.charge_retry_ticks:
                self._request_charge(now)    # запрос или ответ мог потеряться
        if self.phase != Phase.BROKEN and now - self._last_hb >= cfg.heartbeat_period:
            self._heartbeat(now)

    def _decide(self, now: int) -> None:
        cfg = self.env.cfg
        if self.queue:
            task = self.queue[0]
            need = (manhattan(self.pos, task.pickup) + task.distance) * cfg.consume_per_cell
            if self.battery - need < cfg.battery_reserve:
                self._request_charge(now)
                return
            self.queue.pop(0)
            self.current, self.phase = task, Phase.TO_PICKUP
        elif self.battery < cfg.low_battery:
            self._request_charge(now)

    def _request_charge(self, now: int) -> None:
        if not self.require(Permission.REQUEST_RESOURCE):
            return
        self.phase, self.charge_requested_at = Phase.WAIT_CHARGE, now
        self.send(self.charger_manager_id, Performative.REQUEST, Topic.CHARGE_REQUEST,
                  {"pos": self.pos, "battery": round(self.battery, 1),
                   "queue_len": len(self.queue)},
                  conv=f"chg-{self.id}")

    def _advance(self, now: int) -> None:
        if self.phase == Phase.TO_PICKUP:
            target = self.current.pickup
        elif self.phase == Phase.TO_DROPOFF:
            target = self.current.dropoff
        else:
            target = self.station[1]
        arrived = self._move_towards(target)
        if self.phase == Phase.BROKEN or not arrived:
            return
        if self.phase == Phase.TO_PICKUP:
            self.env.world.on_started(self.current.task_id, self.id, now)
            self.phase = Phase.TO_DROPOFF
        elif self.phase == Phase.TO_DROPOFF:
            task = self.current
            self.completed_ids.append(task.task_id)
            if self.env.world.on_completed(task.task_id, self.id, now):
                self.tasks_done += 1
            self.send(self.dispatcher_id, Performative.CONFIRM, Topic.TASK_DONE,
                      {"task_id": task.task_id, "t_done": now}, conv=task.task_id)
            self.current, self.phase = None, Phase.IDLE
        elif self.phase == Phase.TO_CHARGER:
            self.phase = Phase.CHARGING

    def _move_towards(self, target: Point) -> bool:
        """Движение по сетке (сначала по x, потом по y). True, если цель достигнута."""
        x, y = self.pos
        tx, ty = target
        moved = 0
        while moved < self.speed and (x, y) != (tx, ty):
            if x != tx:
                x += 1 if tx > x else -1
            else:
                y += 1 if ty > y else -1
            moved += 1
        self.pos = (x, y)
        self.distance += moved
        self.battery -= moved * self.env.cfg.consume_per_cell
        if self.battery <= 0:
            self.break_down("battery_depleted")
        return self.pos == target

    def _charge(self) -> None:
        cfg = self.env.cfg
        self.battery = min(100.0, self.battery + cfg.charge_rate)
        self.charge_ticks += 1
        if self.battery >= cfg.charge_target:
            self.send(self.charger_manager_id, Performative.INFORM, Topic.CHARGE_RELEASE,
                      {"station_id": self.station[0] if self.station else None})
            self.station, self.phase = None, Phase.IDLE

    def _heartbeat(self, now: int) -> None:
        t, pos, _ = self._backlog(now)
        payload = {
            "pos": self.pos,
            "battery": round(self.battery, 1),
            "phase": self.phase.value,
            "queue_len": len(self.queue) + (1 if self.current else 0),
            "busy_until": t,
            "pos_after_queue": pos,
            "capacity": self.capacity,
            "speed": self.speed,
        }
        if self.env.cfg.assign_ack:
            payload["task_ids"] = ([self.current.task_id] if self.current else []) \
                + [q.task_id for q in self.queue]
            payload["done_ids"] = self.completed_ids[-20:]
        self.send(self.dispatcher_id, Performative.INFORM, Topic.ROBOT_STATE, payload)
        self._last_hb = now

    # ============================== отказ ==============================
    def break_down(self, reason: str) -> None:
        """Отказ робота: все его задачи теряются, heartbeat прекращается."""
        if self.phase == Phase.BROKEN:
            return
        self.phase = Phase.BROKEN
        lost = ([self.current] if self.current else []) + self.queue
        for t in lost:
            self.env.world.on_lost(t.task_id, self.id, self.env.now)
        self.current, self.queue = None, []
        self.env.tracer.log("robot_broken", agent=self.id, reason=reason)