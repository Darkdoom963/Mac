from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

from ...core.message import Message
from ...domain.tasks import TaskDescriptor

if TYPE_CHECKING:
    from ...agents.dispatcher import Dispatcher
    from ...agents.robot import Robot


class AllocationMechanism(ABC):
    """Механизм распределения задач: логика стороны диспетчера и стороны робота.
    Состояние хранится в агентах (d.mech_state), сам объект общий и без состояния."""
    name = "base"

    @abstractmethod
    def dispatcher_on_task(self, d: "Dispatcher", task: TaskDescriptor, now: int) -> None:
        """Новая или отложенная заявка. Должна закончиться d.assign(...) или d.defer(...),
        либо открытием процедуры, которая позже закончится тем же."""

    def dispatcher_on_message(self, d: "Dispatcher", msg: Message, now: int) -> None:
        pass

    def dispatcher_on_tick(self, d: "Dispatcher", now: int) -> None:
        pass

    def robot_on_message(self, r: "Robot", msg: Message, now: int) -> bool:
        """True, если сообщение обработано механизмом."""
        return False

    def robot_on_tick(self, r: "Robot", now: int) -> None:
        pass