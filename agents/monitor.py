from __future__ import annotations

from collections import Counter
from typing import Any, Callable, Dict, List, Optional

from ..core.agent import BaseAgent
from ..core.types import Role, Topic

# Ограничение: принимает аудит-событие, возвращает описание нарушения или None.
Constraint = Callable[[Dict[str, Any]], Optional[str]]


def deadline_constraint(ev: Dict[str, Any]) -> Optional[str]:
    if ev["event"] == "task_done" and ev.get("deadline") is not None:
        t = ev.get("t_done", ev["t"])
        if t > ev["deadline"]:
            return f"Просрочка {ev['task_id']} на {t - ev['deadline']} тиков"
    return None


def charger_capacity_constraint(ev: Dict[str, Any]) -> Optional[str]:
    if ev["event"] == "charge_grant" and ev["occupancy"] > ev["capacity"]:
        return f"Превышена вместимость станции {ev['station']}"
    return None


# Реестр ограничений. Сюда добавляются новые (ЛР3: справедливость, лимиты и т. п.).
DEFAULT_CONSTRAINTS: Dict[str, Constraint] = {
    "deadline": deadline_constraint,
    "charger_capacity": charger_capacity_constraint,
}


class Monitor(BaseAgent):
    role = Role.MONITOR

    def __init__(self, agent_id, env,
                 constraints: Optional[Dict[str, Constraint]] = None) -> None:
        super().__init__(agent_id, env)
        self.constraints = constraints or dict(DEFAULT_CONSTRAINTS)
        self.events: List[Dict[str, Any]] = []
        self.counters: Counter = Counter()
        self.violations: List[Dict[str, Any]] = []

    def on_message(self, msg) -> None:
        if msg.topic != Topic.AUDIT_EVENT:
            return
        ev = msg.content
        self.events.append(ev)
        self.counters[ev["event"]] += 1
        for name, check in self.constraints.items():
            detail = check(ev)
            if detail:
                self.violations.append({"t": self.env.now, "constraint": name,
                                        "detail": detail})
                self.env.tracer.log("violation", constraint=name, detail=detail)