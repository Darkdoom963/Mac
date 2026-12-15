from __future__ import annotations
from abc import ABC, abstractmethod
from .config import NegotiationConfig
from .types import Claim


class ConflictPolicy(ABC):
    """Интерфейс политики разрешения конфликта за слот зарядки."""
    name = "base"
    sanctions = False     # штрафы/эвикция по аренде
    verify = False        # сверка заявки с телеметрией
    preemption = False    # вытеснение удерживающего слот

    def __init__(self, cfg: NegotiationConfig):
        self.cfg = cfg

    @abstractmethod
    def score(self, c: Claim, now: int, rep: float) -> float:
        """Больше - выше приоритет."""

    def preempt_ok(self, chm: float, hold_soc: float, remaining: float, ch_eta: float) -> bool:
        return False

    # --- общие компоненты срочности ---
    def u_batt(self, c: Claim, now: int) -> float:
        return 1.0 / (1.0 + max(c.margin_at(now), 0.0) / self.cfg.t_batt)

    def u_dead(self, c: Claim, now: int) -> float:
        if c.slack is None:
            return 0.0
        s = c.slack - (now - c.t_seen)
        return 1.0 / (1.0 + max(s, 0.0) / self.cfg.t_dead)


class FCFSPolicy(ConflictPolicy):
    name = "fcfs"

    def score(self, c, now, rep):
        return -float(c.t_req)


class PriorityPolicy(ConflictPolicy):
    name = "priority"

    def score(self, c, now, rep):
        k = self.cfg
        return (k.w_batt * self.u_batt(c, now) + k.w_dead * self.u_dead(c, now)
                + k.w_age * (now - c.t_req))


class ReputationPolicy(PriorityPolicy):
    name = "full"

    def __init__(self, cfg, sanctions=True, verify=True, preemption=True, use_rep=True):
        super().__init__(cfg)
        self.sanctions, self.verify = sanctions, verify
        self.preemption, self.use_rep = preemption, use_rep

    def score(self, c, now, rep):
        k = self.cfg
        r = rep if self.use_rep else 1.0
        return (r * (k.w_batt * self.u_batt(c, now) + k.w_dead * self.u_dead(c, now))
                + k.w_age * (now - c.t_req))

    def preempt_ok(self, chm, hold_soc, remaining, ch_eta):
        k = self.cfg
        return (self.preemption
                and hold_soc >= k.preempt_hold_soc
                and k.preempt_floor <= chm < remaining - ch_eta)


def make_policy(name: str, cfg: NegotiationConfig):
    table = {
        "fcfs": lambda c: FCFSPolicy(c),
        "priority": lambda c: PriorityPolicy(c),
        "full": lambda c: ReputationPolicy(c),
        "full-norep": lambda c: ReputationPolicy(c, use_rep=False),
        "full-nopreempt": lambda c: ReputationPolicy(c, preemption=False),
        "full-noverify": lambda c: ReputationPolicy(c, verify=False),
        "full-nosanc": lambda c: ReputationPolicy(c, sanctions=False),
    }
    return table[name](cfg)