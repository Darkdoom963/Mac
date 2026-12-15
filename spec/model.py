from __future__ import annotations

from dataclasses import dataclass
from typing import FrozenSet, List, Tuple

from ..core.types import Permission, Role


@dataclass(frozen=True)
class RoleSpec:
    role: Role
    title: str
    description: str
    cardinality: str
    goals: Tuple[str, ...]
    knowledge: Tuple[str, ...]
    states: Tuple[str, ...]
    actions: Tuple[str, ...]
    permissions: FrozenSet[Permission]
    tools: Tuple[str, ...] = ()


@dataclass(frozen=True)
class ChannelSpec:
    name: str
    src: Role
    dst: Role
    topics: Tuple[str, ...]
    description: str = ""
    implemented: bool = True        # False = канал зарезервирован под ЛР2-4


@dataclass(frozen=True)
class RelationSpec:
    """Связь между ролями для диаграммы ролей."""
    src: Role
    dst: Role
    label: str


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    used_by: Tuple[Role, ...]
    failure_modes: Tuple[str, ...]


@dataclass(frozen=True)
class ResourceSpec:
    name: str
    description: str
    contenders: Tuple[Role, ...]
    conflict: str


@dataclass(frozen=True)
class RuleSpec:
    rule_id: str
    text: str


@dataclass(frozen=True)
class ExtensionPoint:
    lab: str
    name: str
    where: str
    description: str


@dataclass(frozen=True)
class MASSpec:
    name: str
    description: str
    roles: Tuple[RoleSpec, ...]
    channels: Tuple[ChannelSpec, ...]
    relations: Tuple[RelationSpec, ...]
    tools: Tuple[ToolSpec, ...]
    resources: Tuple[ResourceSpec, ...]
    rules: Tuple[RuleSpec, ...]
    extension_points: Tuple[ExtensionPoint, ...]

    def role(self, role: Role) -> RoleSpec:
        for r in self.roles:
            if r.role == role:
                return r
        raise KeyError(role)

    def validate(self) -> List[str]:
        """Проверка согласованности спецификации. Пустой список = ошибок нет."""
        problems: List[str] = []
        roles = {r.role for r in self.roles}
        if len(roles) != len(self.roles):
            problems.append("Дублирующиеся роли")
        for ch in self.channels:
            if ch.src not in roles or ch.dst not in roles:
                problems.append(f"Канал {ch.name}: неизвестная роль")
            if not ch.topics:
                problems.append(f"Канал {ch.name}: нет тем")
        for rel in self.relations:
            if rel.src not in roles or rel.dst not in roles:
                problems.append(f"Связь {rel.label}: неизвестная роль")
        return problems