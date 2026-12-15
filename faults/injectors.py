from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..sim.builder import System


class FaultInjector:
    """Диверсия. install() вызывается один раз перед запуском,
    on_tick() в начале каждого тика. Для атак на сообщения добавляйте функции
    в system.env.bus.interceptors."""
    name = "fault"

    def install(self, system: "System") -> None:
        pass

    def on_tick(self, system: "System", now: int) -> None:
        pass


class RobotBreakdown(FaultInjector):
    """Отказ робота в заданный тик: он теряет задачи и перестаёт слать heartbeat."""
    name = "breakdown"

    def __init__(self, robot_id: str, at_tick: int) -> None:
        self.robot_id, self.at_tick = robot_id, at_tick

    def install(self, system):
        if self.robot_id not in system.robots:
            raise ValueError(
                f"Диверсия breakdown: нет робота '{self.robot_id}'. "
                f"Доступны: {list(system.robots)}")

    def on_tick(self, system, now):
        if now == self.at_tick:
            system.robots[self.robot_id].break_down("injected")


class ToolOutage(FaultInjector):
    """Недоступность внешнего средства (route_planner) на интервале [start, end)."""
    name = "tool_outage"

    def __init__(self, start: int, end: int) -> None:
        self.start, self.end = start, end

    def on_tick(self, system, now):
        if now == self.start:
            system.env.tools.route_planner.available = False
            system.env.tracer.log("fault", fault="tool_outage_start")
        elif now == self.end:
            system.env.tools.route_planner.available = True
            system.env.tracer.log("fault", fault="tool_outage_end")


def parse_fault(spec: str) -> FaultInjector:
    """Разбор строки из командной строки:
    'breakdown:robot_2@50'  или  'tool_outage:30-80'."""
    kind, _, arg = spec.partition(":")
    if kind == "breakdown":
        rid, _, t = arg.partition("@")
        return RobotBreakdown(rid, int(t))
    if kind == "tool_outage":
        a, _, b = arg.partition("-")
        return ToolOutage(int(a), int(b))
    raise ValueError(f"Неизвестная диверсия: {spec}")