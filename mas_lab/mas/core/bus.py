from __future__ import annotations

import random
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Sequence, Set, Tuple

from .message import Message
from .tracer import Tracer
from .types import Role
from ..spec.model import ChannelSpec

# Перехватчик может изменить сообщение или вернуть None (потерять его).
# Это точка вставки диверсий в ЛР4.
Interceptor = Callable[[Message], Optional[Message]]


@dataclass
class BusStats:
    sent: int = 0          # сообщения, прошедшие проверку каналов (стоимость коммуникации)
    delivered: int = 0
    dropped: int = 0       # потеряны (loss_prob или перехватчик)
    blocked: int = 0       # запрещены каналами архитектуры
    payload_bytes: int = 0
    by_topic: Counter = field(default_factory=Counter)
    by_performative: Counter = field(default_factory=Counter)
    by_pair: Counter = field(default_factory=Counter)
    by_role_pair: Counter = field(default_factory=Counter)


class MessageBus:
    def __init__(self, tracer: Tracer, rng: random.Random,
                 channels: Sequence[ChannelSpec],
                 latency: int = 1, loss_prob: float = 0.0) -> None:
        if latency < 1:
            raise ValueError("latency должен быть >= 1")
        self.tracer = tracer
        self.rng = rng
        self.latency = latency
        self.loss_prob = loss_prob
        self._allowed: Dict[Tuple[Role, Role], Set[str]] = {}
        for ch in channels:
            self._allowed.setdefault((ch.src, ch.dst), set()).update(ch.topics)
        self.roles: Dict[str, Role] = {}
        self._by_role: Dict[Role, List[str]] = defaultdict(list)
        self._inbox: Dict[str, List[Message]] = {}
        self._in_flight: List[Message] = []
        self.interceptors: List[Interceptor] = []
        self.stats = BusStats()
        self._next_id = 1

    # --- реестр агентов (каталог, «жёлтые страницы»)
    def register(self, agent_id: str, role: Role) -> None:
        self.roles[agent_id] = role
        self._by_role[role].append(agent_id)
        self._inbox[agent_id] = []

    def agents_with_role(self, role: Role) -> List[str]:
        return list(self._by_role.get(role, []))

    # --- передача сообщений
    def send(self, msg: Message, now: int) -> bool:
        msg.msg_id = self._next_id
        self._next_id += 1
        msg.sent_at = now
        src, dst = self.roles.get(msg.sender), self.roles.get(msg.receiver)
        if src is None or dst is None or msg.topic not in self._allowed.get((src, dst), set()):
            self.stats.blocked += 1
            self.tracer.log("msg_blocked", sender=msg.sender, receiver=msg.receiver,
                            topic=msg.topic, msg_id=msg.msg_id)
            return False

        self.stats.sent += 1
        self.stats.by_topic[msg.topic] += 1
        self.stats.by_performative[msg.performative.value] += 1
        self.stats.by_pair[(msg.sender, msg.receiver)] += 1
        self.stats.by_role_pair[(src.value, dst.value)] += 1
        self.stats.payload_bytes += len(repr(msg.content))

        for ic in self.interceptors:
            msg = ic(msg)  # type: ignore[assignment]
            if msg is None:
                self.stats.dropped += 1
                self.tracer.log("msg_dropped", reason="interceptor")
                return False
        if self.loss_prob > 0 and self.rng.random() < self.loss_prob:
            self.stats.dropped += 1
            self.tracer.log("msg_dropped", reason="loss", sender=msg.sender,
                            receiver=msg.receiver, topic=msg.topic, msg_id=msg.msg_id)
            return False

        msg.deliver_at = now + self.latency
        self._in_flight.append(msg)
        self.tracer.log("msg", sender=msg.sender, receiver=msg.receiver,
                        perf=msg.performative.value, topic=msg.topic,
                        msg_id=msg.msg_id, conv=msg.conversation_id)
        return True

    def deliver(self, now: int) -> None:
        due = [m for m in self._in_flight if m.deliver_at <= now]
        if not due:
            return
        self._in_flight = [m for m in self._in_flight if m.deliver_at > now]
        for m in due:
            self._inbox[m.receiver].append(m)
            self.stats.delivered += 1

    def receive(self, agent_id: str) -> List[Message]:
        msgs = self._inbox[agent_id]
        self._inbox[agent_id] = []
        return msgs