from __future__ import annotations
from dataclasses import dataclass
from enum import Enum
from typing import Optional

CHARGE_CHANNEL = "charge"


class ChargeTopic(str, Enum):
    REQUEST = "charge.request"
    GRANT = "charge.grant"
    WAIT = "charge.wait"
    ARRIVED = "charge.arrived"
    RELEASE = "charge.release"
    PREEMPT = "charge.preempt"
    SANCTION = "charge.sanction"


ROBOT_TO_ARBITER = {ChargeTopic.REQUEST, ChargeTopic.ARRIVED, ChargeTopic.RELEASE}
ARBITER_TO_ROBOT = {ChargeTopic.GRANT, ChargeTopic.WAIT, ChargeTopic.PREEMPT, ChargeTopic.SANCTION}


@dataclass
class Claim:
    rid: int
    t_req: int
    t_seen: int
    battery: float
    cap: float
    burn: float
    eta: float
    need: float
    slack: Optional[float] = None
    tburn: Optional[float] = None   # расход энергии в пути, энергии/такт
    vburn: Optional[float] = None   # расход стоящего робота (для сверки с телеметрией)

    def margin_at(self, now: int) -> float:
        """Тактов до обязательного выезда на зарядку (с учётом энергии на дорогу)."""
        tb = self.burn if self.tburn is None else self.tburn
        return (self.battery - tb * self.eta) / max(self.burn, 1e-9) - (now - self.t_seen)


@dataclass
class Out:
    rid: int              # адресат (робот)
    topic: ChargeTopic
    payload: dict


@dataclass
class Slot:
    sid: int
    holder: Optional[int] = None
    reserved_for: Optional[int] = None
    grant_deadline: int = 0
    lease_end: int = 0
    lease_ticks: int = 0
    busy_until: int = 0
    charging_since: int = 0
    holder_claim: Optional[Claim] = None
    preempt_by: Optional[int] = None
    preempt_deadline: int = 0
    last_preempt_msg: int = -99
    # очередь "следующий": получил grant заранее, пока слот ещё занят
    nxt: Optional[Claim] = None
    nxt_lease: int = 0
    nxt_deadline: int = 0

    def is_free(self) -> bool:
        return self.holder is None and self.reserved_for is None

    def reset(self) -> None:
        self.__dict__.update(Slot(self.sid).__dict__)