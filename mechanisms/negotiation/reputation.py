from __future__ import annotations
from .config import NegotiationConfig


class ReputationBook:
    def __init__(self, cfg: NegotiationConfig):
        self.cfg = cfg
        self.r: dict[int, float] = {}

    def get(self, rid: int) -> float:
        return self.r.get(rid, 1.0)

    def penalize(self, rid: int, amount: float) -> None:
        self.r[rid] = max(self.cfg.rep_min, self.get(rid) - amount)

    def reward(self, rid: int) -> None:
        self.r[rid] = min(1.0, self.get(rid) + self.cfg.rep_reward)

    def recover(self) -> None:
        for k in self.r:
            self.r[k] = min(1.0, self.r[k] + self.cfg.rep_recover)