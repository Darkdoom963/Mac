from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any, Dict, Optional

from .message import Message
from .types import Performative, Permission, Role, Topic
from ..domain.geometry import euclid
from ..domain.tools import ToolUnavailable

if TYPE_CHECKING:
    from ..env import Environment


class BaseAgent:
    """Базовый агент: почтовый ящик, полномочия, отправка сообщений, цикл step()."""
    role: Role

    def __init__(self, agent_id: str, env: "Environment") -> None:
        self.id = agent_id
        self.env = env
        self.beliefs: Dict[str, Any] = {}
        self.monitor_id: Optional[str] = None
        self.permissions = env.spec.role(self.role).permissions
        env.bus.register(self.id, self.role)

    @property
    def state(self) -> str:
        return "active"

    # --- полномочия
    def can(self, perm: Permission) -> bool:
        return perm in self.permissions

    def require(self, perm: Permission) -> bool:
        if self.can(perm):
            return True
        self.env.tracer.log("permission_denied", agent=self.id, permission=perm.value)
        return False

    # --- коммуникация
    def send(self, to: str, performative: Performative, topic: str,
             content: Optional[Dict[str, Any]] = None, conv: Optional[str] = None) -> bool:
        msg = Message(self.id, to, performative, topic, dict(content or {}), conv)
        return self.env.bus.send(msg, self.env.now)

    def broadcast(self, role: Role, performative: Performative, topic: str,
                  content: Optional[Dict[str, Any]] = None, conv: Optional[str] = None) -> int:
        n = 0
        for rid in self.env.bus.agents_with_role(role):
            if rid != self.id:
                self.send(rid, performative, topic, content, conv)
                n += 1
        return n

    def audit(self, event: str, **data: Any) -> None:
        if self.monitor_id:
            self.send(self.monitor_id, Performative.INFORM, Topic.AUDIT_EVENT,
                      {"event": event, "t": self.env.now, **data})

    # --- внешнее средство с деградацией
    def eta(self, a, b, speed: float) -> int:
        if self.can(Permission.USE_ROUTE_PLANNER):
            try:
                return self.env.tools.route_planner.eta(a, b, speed)
            except ToolUnavailable:
                self.env.tracer.log("tool_fallback", agent=self.id, tool="route_planner")
        # деградированная оценка: по прямой (занижает реальное время)
        return math.ceil(euclid(a, b) / max(speed, 1))

    # --- жизненный цикл
    def step(self, now: int) -> None:
        for msg in self.env.bus.receive(self.id):
            self.on_message(msg)
        self.act(now)

    def on_message(self, msg: Message) -> None:  # переопределяется в потомках
        pass

    def act(self, now: int) -> None:             # переопределяется в потомках
        pass