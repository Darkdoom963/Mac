from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Optional

from .types import Performative


@dataclass
class Message:
    sender: str
    receiver: str
    performative: Performative
    topic: str
    content: Dict[str, Any] = field(default_factory=dict)
    conversation_id: Optional[str] = None
    msg_id: int = 0          # присваивает шина
    sent_at: int = -1
    deliver_at: int = -1