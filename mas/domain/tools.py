from __future__ import annotations

import math

from .geometry import manhattan


class ToolUnavailable(Exception):
    """Внешнее средство недоступно."""


class RoutePlanner:
    """Внешнее средство: оценка времени в пути. available=False моделирует диверсию ЛР4."""
    name = "route_planner"

    def __init__(self) -> None:
        self.available = True
        self.calls = 0
        self.failures = 0

    def eta(self, a, b, speed: float) -> int:
        self.calls += 1
        if not self.available:
            self.failures += 1
            raise ToolUnavailable(self.name)
        return math.ceil(manhattan(a, b) / max(speed, 1))


class ToolBox:
    def __init__(self) -> None:
        self.route_planner = RoutePlanner()