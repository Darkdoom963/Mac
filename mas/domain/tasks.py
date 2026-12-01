from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import List, Optional, Tuple

from .geometry import Point, manhattan


@dataclass(frozen=True)
class TaskDescriptor:
    """Неизменяемое описание заявки. Именно оно передаётся в сообщениях."""
    task_id: str
    pickup: Point
    dropoff: Point
    created_at: int
    deadline: int
    priority: int = 1
    weight: float = 1.0

    @property
    def distance(self) -> int:
        return manhattan(self.pickup, self.dropoff)


class TaskStatus(str, Enum):
    NEW = "new"
    ASSIGNED = "assigned"
    IN_PROGRESS = "in_progress"
    DONE = "done"
    FAILED = "failed"


@dataclass
class TaskRecord:
    """Истинное состояние заявки в журнале мира. Агенты его напрямую не читают."""
    desc: TaskDescriptor
    status: TaskStatus = TaskStatus.NEW
    assigned_to: Optional[str] = None
    started_at: Optional[int] = None
    completed_at: Optional[int] = None
    attempts: int = 0
    history: List[Tuple[int, str, str]] = field(default_factory=list)