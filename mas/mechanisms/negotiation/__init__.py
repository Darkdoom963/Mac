from .base import ConflictPolicy
from .policies import FCFSPolicy, LowBatteryFirstPolicy

CONFLICT_POLICIES = {
    FCFSPolicy.name: FCFSPolicy,
    LowBatteryFirstPolicy.name: LowBatteryFirstPolicy,
}


def create_conflict_policy(name: str) -> ConflictPolicy:
    try:
        return CONFLICT_POLICIES[name]()
    except KeyError:
        raise ValueError(
            f"Неизвестная политика '{name}'. Доступны: {list(CONFLICT_POLICIES)}")