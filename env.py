from __future__ import annotations

import random
from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .config import ScenarioConfig
    from .core.bus import MessageBus
    from .core.tracer import Tracer
    from .domain.tools import ToolBox
    from .domain.world import World
    from .mechanisms.allocation.base import AllocationMechanism
    from .mechanisms.negotiation.base import ConflictPolicy
    from .spec.model import MASSpec


@dataclass
class Environment:
    """Общий контекст: шина, мир, инструменты, подключаемые механизмы."""
    cfg: "ScenarioConfig"
    spec: "MASSpec"
    rng: random.Random            # поток заявок (одинаков для всех механизмов при одном seed)
    tracer: "Tracer"
    bus: "MessageBus"
    world: "World"
    tools: "ToolBox"
    allocation: "AllocationMechanism"
    conflict_policy: "ConflictPolicy"
    now: int = 0