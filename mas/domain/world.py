from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List

from .geometry import Point
from .tasks import TaskDescriptor, TaskRecord, TaskStatus


@dataclass
class ChargingStation:
    station_id: str
    pos: Point
    capacity: int


class World:
    """Физический мир и журнал истины. Метрики считаются по нему."""

    def __init__(self, width: int, height: int, stations: List[ChargingStation]) -> None:
        self.width = width
        self.height = height
        self.stations = stations
        self.tasks: Dict[str, TaskRecord] = {}
        self.duplicate_completions = 0

    def add_task(self, desc: TaskDescriptor) -> None:
        self.tasks[desc.task_id] = TaskRecord(desc)

    def on_assigned(self, task_id: str, robot_id: str, now: int) -> None:
        rec = self.tasks[task_id]
        if rec.status == TaskStatus.DONE:
            return
        rec.status = TaskStatus.ASSIGNED
        rec.assigned_to = robot_id
        rec.attempts += 1
        rec.history.append((now, "assigned", robot_id))

    def on_started(self, task_id: str, robot_id: str, now: int) -> None:
        rec = self.tasks[task_id]
        if rec.status != TaskStatus.DONE:
            rec.status = TaskStatus.IN_PROGRESS
            if rec.started_at is None:
                rec.started_at = now
            rec.history.append((now, "started", robot_id))

    def on_completed(self, task_id: str, robot_id: str, now: int) -> bool:
        """True, если это первое выполнение; False, если задача уже была выполнена (дубль)."""
        rec = self.tasks[task_id]
        if rec.status == TaskStatus.DONE:
            self.duplicate_completions += 1
            return False
        rec.status = TaskStatus.DONE
        rec.assigned_to = robot_id
        rec.completed_at = now
        rec.history.append((now, "done", robot_id))
        return True

    def on_lost(self, task_id: str, robot_id: str, now: int) -> None:
        """Робот вышел из строя вместе с задачей: она возвращается в состояние NEW."""
        rec = self.tasks[task_id]
        if rec.status != TaskStatus.DONE and rec.assigned_to == robot_id:
            rec.status = TaskStatus.NEW
            rec.assigned_to = None
            rec.history.append((now, "lost", robot_id))