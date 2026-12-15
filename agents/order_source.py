from __future__ import annotations

from typing import Any, Dict

from ..core.agent import BaseAgent
from ..core.types import Performative, Permission, Role, Topic
from ..domain.geometry import manhattan
from ..domain.tasks import TaskDescriptor


class OrderSource(BaseAgent):
    role = Role.ORDER_SOURCE

    def __init__(self, agent_id, env, dispatcher_id: str) -> None:
        super().__init__(agent_id, env)
        self.dispatcher_id = dispatcher_id
        self.generated = 0
        self.notified: Dict[str, int] = {}   # task_id -> тик получения уведомления
        # task_id -> {"desc", "sent" (тик последней отправки), "tries"}
        self.pending: Dict[str, Dict[str, Any]] = {}
        self.resends = 0
        self.gave_up = 0

    @property
    def state(self) -> str:
        return "finished" if self.generated >= self.env.cfg.n_tasks else "generating"

    def act(self, now: int) -> None:
        cfg = self.env.cfg
        if self.generated < cfg.n_tasks and self.env.rng.random() < cfg.arrival_rate:
            self._publish(now)
        if cfg.order_ack:
            self._retry(now)

    def _send_new(self, desc: TaskDescriptor) -> None:
        self.send(self.dispatcher_id, Performative.REQUEST, Topic.TASK_NEW,
                  {"task": desc}, conv=desc.task_id)

    def _retry(self, now: int) -> None:
        cfg = self.env.cfg
        for tid, p in list(self.pending.items()):
            if now - p["sent"] < cfg.order_retry:
                continue
            if p["tries"] >= cfg.order_max_tries:
                del self.pending[tid]
                self.gave_up += 1
                self.env.tracer.log("order_giveup", task=tid, tries=p["tries"])
                continue
            p["sent"] = now
            p["tries"] += 1
            self.resends += 1
            self._send_new(p["desc"])

    def _publish(self, now: int) -> None:
        if not self.require(Permission.PUBLISH_TASK):
            return
        rng, w, cfg = self.env.rng, self.env.world, self.env.cfg
        pickup = (rng.randrange(w.width), rng.randrange(w.height))
        dropoff = (rng.randrange(w.width), rng.randrange(w.height))
        dist = manhattan(pickup, dropoff)
        self.generated += 1
        desc = TaskDescriptor(
            task_id=f"T{self.generated:03d}",
            pickup=pickup,
            dropoff=dropoff,
            created_at=now,
            deadline=now + cfg.deadline_base
                     + int(cfg.deadline_slack * (dist + (w.width + w.height) / 2)),
            priority=rng.randint(1, 3),
            weight=round(rng.uniform(0.5, cfg.max_task_weight), 2),
        )
        w.add_task(desc)
        if cfg.order_ack:
            self.pending[desc.task_id] = {"desc": desc, "sent": now, "tries": 1}
        self._send_new(desc)

    def on_message(self, msg) -> None:
        if msg.topic == Topic.TASK_RECEIVED:
            self.pending.pop(msg.content["task_id"], None)
        elif msg.topic in (Topic.TASK_DONE, Topic.TASK_FAIL):
            tid = msg.content["task_id"]
            self.notified[tid] = self.env.now
            self.pending.pop(tid, None)   # результат — тоже неявное подтверждение