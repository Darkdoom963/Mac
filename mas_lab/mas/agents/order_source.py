from __future__ import annotations

from typing import Dict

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
        self.notified: Dict[str, int] = {}     # task_id -> тик получения уведомления

    @property
    def state(self) -> str:
        return "finished" if self.generated >= self.env.cfg.n_tasks else "generating"

    def act(self, now: int) -> None:
        cfg = self.env.cfg
        if self.generated < cfg.n_tasks and self.env.rng.random() < cfg.arrival_rate:
            self._publish(now)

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
        self.send(self.dispatcher_id, Performative.REQUEST, Topic.TASK_NEW,
                  {"task": desc}, conv=desc.task_id)

    def on_message(self, msg) -> None:
        if msg.topic in (Topic.TASK_DONE, Topic.TASK_FAIL):
            self.notified[msg.content["task_id"]] = self.env.now