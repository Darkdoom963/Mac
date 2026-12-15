from __future__ import annotations
from dataclasses import dataclass
from typing import Optional

from .config import NegotiationConfig
from .types import ChargeTopic as T


@dataclass
class RobotView:
    battery: float
    cap: float
    burn: float                       # худший расход, энергии/такт
    eta: float                        # тактов до станции
    slack: Optional[float] = None     # min(дедлайн - now - остаток работы)
    charging: bool = False
    burn_idle: Optional[float] = None  # расход в простое (на паузе)
    burn_travel: Optional[float] = None

    @property
    def soc(self) -> float:
        return self.battery / self.cap

    @property
    def margin(self) -> float:
        tb = self.burn if self.burn_travel is None else self.burn_travel
        return (self.battery - tb * self.eta) / max(self.burn, 1e-9)


class ChargeClient:
    IDLE, ASKING, GRANTED, CHARGING = range(4)

    def __init__(self, rid: int, cfg: NegotiationConfig, selfish: bool = False):
        self.rid, self.cfg, self.selfish = rid, cfg, selfish
        self.state = self.IDLE
        self.last_req = -10**9
        self.eta_wait = 0.0
        self.cool_until = 0
        self.hold_left: Optional[int] = None
        self.paused = False        # ждёт слот: сбросил задачи, новых не берёт (гистерезис)
        self.force_req = False     # вытеснен: подать заявку снова, не дожидаясь порога SoC
        self._rel: list[tuple[int, dict]] = []

    @property
    def go_to_station(self) -> bool:
        return self.state == self.GRANTED

    def accept_tasks(self, v: RobotView) -> bool:
        """Переговорное решение: работать, пока ждём, или встать на паузу.
        Пауза необратима до grant (иначе eta_wait «мигает» и робот дёргается)."""
        if self.state in (self.GRANTED, self.CHARGING):
            return False
        if self.state == self.ASKING:
            if not self.paused and v.margin - self.eta_wait <= self.cfg.safe_margin:
                self.paused = True
            return not self.paused
        return True

    def step(self, now: int, v: RobotView) -> list[tuple]:
        out = []
        while self._rel and self._rel[0][0] <= now:
            out.append((T.RELEASE, self._rel.pop(0)[1]))
        c = self.cfg
        if self.state == self.IDLE:
            if (v.soc <= c.soc_request or self.force_req) and not v.charging and now >= self.cool_until:
                self.paused, self.eta_wait, self.force_req = False, 0.0, False
                out.append(self._request(now, v))
                self.state = self.ASKING
        elif self.state == self.ASKING:
            if now - self.last_req >= c.req_retry:
                out.append(self._request(now, v))
        elif self.state == self.GRANTED:
            if v.charging:
                self.state, self.hold_left = self.CHARGING, None
                out.append((T.ARRIVED, {}))
        elif self.state == self.CHARGING:
            if v.battery >= v.cap * c.soc_target:
                if self.selfish and self.hold_left is None:
                    self.hold_left = c.selfish_hold
                if self.hold_left is not None and self.hold_left > 0:
                    self.hold_left -= 1
                else:
                    out += self._release(now, False)
        return out

    def on_message(self, topic, payload: dict, now: int) -> list[tuple]:
        out = []
        if topic == T.GRANT:
            if self.state in (self.IDLE, self.ASKING):
                self.state, self.paused = self.GRANTED, False
        elif topic == T.WAIT:
            if self.state == self.ASKING:
                self.eta_wait = payload.get("eta_wait", 0.0)
        elif topic == T.PREEMPT:
            if self.state == self.CHARGING:
                out += self._release(now, True)
        elif topic == T.SANCTION:
            if payload.get("evict") and self.state == self.CHARGING:
                out += self._release(now, False)
            elif payload.get("kind") == "no_show" and self.state == self.GRANTED:
                self.state, self.paused = self.IDLE, False
                self.cool_until = now + self.cfg.req_retry
        return out

    # --- внутреннее ---
    def _request(self, now, v):
        self.last_req = now
        batt = v.battery * (self.cfg.selfish_understate if self.selfish else 1.0)
        # на паузе робот реально тратит только расход простоя
        burn = v.burn_idle if (self.paused and v.burn_idle is not None) else v.burn
        return (T.REQUEST, dict(battery=batt, cap=v.cap, burn=burn, eta=v.eta,
                                need=max(0.0, v.cap * self.cfg.soc_target - v.battery),
                                slack=v.slack, tburn=v.burn_travel))

    def _release(self, now, preempted):
        p = {"preempted": preempted}
        self._rel += [(now + 2, p), (now + 4, p)]
        self.state, self.cool_until, self.hold_left = self.IDLE, now + 3, None
        self.paused, self.force_req = False, preempted
        return [(T.RELEASE, p)]