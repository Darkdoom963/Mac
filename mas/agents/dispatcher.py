from __future__ import annotations

from collections import defaultdict
from typing import Any, Dict, List, Optional, Set

from ..core.agent import BaseAgent
from ..core.types import Performative, Permission, Role, Topic
from ..domain.tasks import TaskDescriptor


class Dispatcher(BaseAgent):
    role = Role.DISPATCHER

    def __init__(self, agent_id, env, order_source_id: str,
                 monitor_id: Optional[str] = None) -> None:
        super().__init__(agent_id, env)
        self.order_source_id = order_source_id
        self.monitor_id = monitor_id
        self.tasks: Dict[str, TaskDescriptor] = {}
        self.status: Dict[str, str] = {}              # pending | assigned | done
        self.owner: Dict[str, str] = {}               # task_id -> robot_id
        self.pending: List[TaskDescriptor] = []       # отложенные заявки
        self.retry_at: Dict[str, int] = {}
        self.refused_by: Dict[str, Set[str]] = defaultdict(set)
        self.robots: Dict[str, Dict[str, Any]] = {}   # убеждения о роботах (из heartbeat)
        self.dead: Set[str] = set()                   # роботы, подозреваемые в отказе
        self.mech_state: Dict[str, Any] = {}          # состояние механизма распределения
        self.first_assigned: Dict[str, int] = {}   # task_id -> тик первого назначения
        self.defer_count = 0                       # неудачные попытки размещения
        self.decline_count = 0                     # отказы роботов
        self.assigned_at: Dict[str, int] = {}      # task_id -> тик последней отправки назначения
        self.resends = 0
        self.holders: Dict[str, Set[str]] = defaultdict(set)   # кому задача выдавалась
        self.cancel_sent_at: Dict[tuple, int] = {}
        self.cancels = 0
    # ================= API для механизмов распределения (ЛР2) =================
    def candidate_robots(self, task: TaskDescriptor) -> List[str]:
        """Роботы, которым можно предложить задачу (не в отказе и не отказывались от неё)."""
        refused = self.refused_by[task.task_id]
        return [r for r in self.env.bus.agents_with_role(Role.ROBOT)
                if r not in self.dead and r not in refused]

    def estimate_finish(self, rid: str, task: TaskDescriptor, now: int) -> Optional[float]:
        """Прогноз времени завершения задачи у робота по УБЕЖДЕНИЯМ диспетчера.
        None = по имеющимся данным робот задачу взять не может."""
        b = self.robots.get(rid)
        if b is None or rid in self.dead:
            return None
        if task.weight > b["capacity"] or b["queue_len"] >= self.env.cfg.max_queue:
            return None
        start = max(b["busy_until"], now)
        return (start + self.eta(b["pos_after_queue"], task.pickup, b["speed"])
                + self.eta(task.pickup, task.dropoff, b["speed"]))

    def assign(self, task: TaskDescriptor, rid: str, topic: str = Topic.TASK_ASSIGN,
               performative: Performative = Performative.REQUEST) -> bool:
        """Закрепить задачу за роботом и отправить ему сообщение."""
        if not self.require(Permission.ASSIGN_TASK):
            return False
        now = self.env.now
        b = self.robots.get(rid)
        if b is not None:
            # оптимистично обновляем убеждения до следующего heartbeat
            f = self.estimate_finish(rid, task, now)
            if f is not None:
                b["busy_until"], b["pos_after_queue"] = f, task.dropoff
            b["queue_len"] += 1
        self.status[task.task_id] = "assigned"
        self.first_assigned.setdefault(task.task_id, now)
        self.assigned_at[task.task_id] = now
        self.owner[task.task_id] = rid
        self._cancel_others(task.task_id, keep=rid)
        self.holders[task.task_id].add(rid)
        self.env.tracer.log("assign", agent=self.id, task=task.task_id, robot=rid,
                            mechanism=self.env.allocation.name)
        return self.send(rid, performative, topic, {"task": task}, conv=task.task_id)

    def defer(self, task: TaskDescriptor, delay: Optional[int] = None) -> None:
        """Отложить заявку и повторить попытку через delay тиков (по умолчанию retry_period)."""
        tid = task.task_id
        self.defer_count += 1
        self.status[tid] = "pending"
        if all(t.task_id != tid for t in self.pending):
            self.pending.append(task)
        d = self.env.cfg.retry_period if delay is None else delay
        self.retry_at[tid] = self.env.now + d

    # ======================= обработка сообщений =======================
    def on_message(self, msg) -> None:
        now, topic = self.env.now, msg.topic
        if topic == Topic.TASK_NEW:
            self._on_new_task(msg.content["task"], now)
        elif topic == Topic.ROBOT_STATE:
            self._on_heartbeat(msg, now)
        elif topic == Topic.TASK_DONE:
            self._on_done(msg, now)
        elif topic == Topic.TASK_DECLINE:
            self._on_decline(msg, now)
        else:
            # ставки и прочее: обрабатывает выбранный механизм распределения
            self.env.allocation.dispatcher_on_message(self, msg, now)

    def _on_new_task(self, task: TaskDescriptor, now: int) -> None:
        if self.env.cfg.order_ack:
            self.send(self.order_source_id, Performative.CONFIRM,
                      Topic.TASK_RECEIVED, {"task_id": task.task_id},
                      conv=task.task_id)
        if task.task_id in self.tasks:
            return
        self.tasks[task.task_id] = task
        self.status[task.task_id] = "pending"
        self.env.allocation.dispatcher_on_task(self, task, now)

    def _on_heartbeat(self, msg, now: int) -> None:
        content = dict(msg.content)
        content["last_seen"] = now
        self.robots[msg.sender] = content
        if msg.sender in self.dead:
            self.dead.discard(msg.sender)
            self.env.tracer.log("robot_revived", agent=self.id, robot=msg.sender)
        if self.env.cfg.assign_ack:
            self._reconcile(msg.sender, content, now)

    def _on_done(self, msg, now: int) -> None:
        self._complete(msg.content["task_id"], msg.sender,
                       msg.content.get("t_done"))

    def _complete(self, tid: str, rid: str, t_done: Optional[int] = None) -> None:
        if self.status.get(tid) == "done":
            self.env.tracer.log("duplicate_done", agent=self.id,
                                task=tid, robot=rid)
            return
        self.status[tid] = "done"
        self.owner.pop(tid, None)
        task = self.tasks.get(tid)
        self.audit("task_done", task_id=tid, robot=rid,
                   deadline=task.deadline if task else None,
                   t_done=t_done if t_done is not None else self.env.now)
        self.send(self.order_source_id, Performative.INFORM, Topic.TASK_DONE,
                  {"task_id": tid}, conv=tid)
        self._cancel_others(tid, keep=rid)

    def _on_decline(self, msg, now: int) -> None:
        tid = msg.content["task_id"]
        self.holders[tid].discard(msg.sender)
        if self.owner.get(tid) == msg.sender and self.status.get(tid) == "assigned":
            del self.owner[tid]
            self.decline_count += 1
            self.refused_by[tid].add(msg.sender)
            self.env.tracer.log("declined", agent=self.id, task=tid, robot=msg.sender,
                                reason=msg.content.get("reason"))
            self.defer(self.tasks[tid], delay=0)
    # ============================ такты ============================
    def act(self, now: int) -> None:
        self._check_liveness(now)
        self.env.allocation.dispatcher_on_tick(self, now)
        self._retry_pending(now)

    def _check_liveness(self, now: int) -> None:
        """Правило R6: нет heartbeat дольше H*k тиков, значит робот подозревается в отказе."""
        cfg = self.env.cfg
        timeout = cfg.heartbeat_period * cfg.liveness_factor
        for rid, b in self.robots.items():
            if rid in self.dead or now - b["last_seen"] <= timeout:
                continue
            self.dead.add(rid)
            self.env.tracer.log("robot_declared_dead", agent=self.id, robot=rid)
            self.audit("robot_dead", robot=rid)
            for tid, owner in list(self.owner.items()):
                if owner == rid and self.status.get(tid) == "assigned":
                    del self.owner[tid]
                    if cfg.task_cancel:
                        self._send_cancel(tid, rid)
                        self.holders[tid].discard(rid)
                    self.defer(self.tasks[tid], delay=0)
                    self.audit("task_reassigned", task_id=tid, from_robot=rid)

    def _retry_pending(self, now: int) -> None:
        ready = [t for t in self.pending if self.retry_at.get(t.task_id, 0) <= now]
        if not ready:
            return
        ready_ids = {t.task_id for t in ready}
        self.pending = [t for t in self.pending if t.task_id not in ready_ids]
        ready.sort(key=lambda t: (-t.priority, t.deadline))   # приоритет, затем срочность
        for task in ready:
            if self.status.get(task.task_id) != "pending":
                continue
            if not self.candidate_robots(task):
                self.refused_by[task.task_id].clear()
            self.env.allocation.dispatcher_on_task(self, task, now)

    def _reconcile(self, rid: str, content: dict, now: int) -> None:
        """Сверка назначений с отчётом робота (устойчивость к потере сообщений)."""
        grace = self.env.cfg.ack_grace
        held = set(content.get("task_ids", ()))
        done = set(content.get("done_ids", ()))
        for tid, owner in list(self.owner.items()):
            if owner != rid or self.status.get(tid) != "assigned":
                continue
            if tid in done:                       # task.done потерялось по дороге
                self.env.tracer.log("done_recovered", agent=self.id, task=tid, robot=rid)
                self._complete(tid, rid)
            elif tid not in held and now - self.assigned_at.get(tid, now) >= grace:
                self.assigned_at[tid] = now
                self.resends += 1
                self.env.tracer.log("assign_resent", agent=self.id, task=tid, robot=rid)
                self.send(rid, Performative.REQUEST, Topic.TASK_ASSIGN,
                          {"task": self.tasks[tid]}, conv=tid)
        if self.env.cfg.task_cancel:
            for tid in held:                      # робот держит выполненную или уже не свою задачу
                if tid not in done and self.owner.get(tid) != rid:
                    last = self.cancel_sent_at.get((tid, rid), -10 ** 9)
                    if now - last >= 2:
                        self._send_cancel(tid, rid)

    def _cancel_others(self, tid: str, keep: str) -> None:
        """Снять задачу со всех прочих держателей (инвариант R4)."""
        if not self.env.cfg.task_cancel:
            return
        for rid in sorted(list(self.holders.get(tid, ()))):
            if rid != keep:
                self._send_cancel(tid, rid)
                self.holders[tid].discard(rid)

    def _send_cancel(self, tid: str, rid: str) -> None:
        if not self.require(Permission.ASSIGN_TASK):
            return
        self.cancel_sent_at[(tid, rid)] = self.env.now
        self.cancels += 1
        self.env.tracer.log("task_cancel", agent=self.id, task=tid, robot=rid)
        self.send(rid, Performative.REQUEST, Topic.TASK_CANCEL,
                  {"task_id": tid}, conv=tid)