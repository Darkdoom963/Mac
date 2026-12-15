from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Dict, List, Sequence


class ConflictPolicy(ABC):
    """Политика выбора победителей при конфликте за слоты зарядки.
    Элемент очереди: {"robot", "t_req", "pos", "battery", "queue_len"}."""
    name = "base"

    @abstractmethod
    def select(self, queue: Sequence[Dict[str, Any]], free_slots: int,
               now: int) -> List[Dict[str, Any]]:
        """Вернуть не более free_slots запросов, которые получают слот сейчас."""