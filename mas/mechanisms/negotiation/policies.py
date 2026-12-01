from __future__ import annotations

from .base import ConflictPolicy


class FCFSPolicy(ConflictPolicy):
    """Первым пришёл, первым обслужен. Базовая линия ЛР3 («до» введения механизма)."""
    name = "fcfs"

    def select(self, queue, free_slots, now):
        return sorted(queue, key=lambda r: (r["t_req"], r["robot"]))[:free_slots]


class LowBatteryFirstPolicy(ConflictPolicy):
    """Приоритет у робота с наименьшим зарядом."""
    name = "low_battery_first"

    def select(self, queue, free_slots, now):
        return sorted(queue, key=lambda r: (r["battery"], r["t_req"], r["robot"]))[:free_slots]