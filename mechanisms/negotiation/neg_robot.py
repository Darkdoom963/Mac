"""Робот ЛР3: эгоизм, расход вне движения и режим переговоров (протокол charge)."""
from __future__ import annotations

import math
import random
from collections import Counter
from typing import List, Optional

from ...agents.robot import Phase, Robot
from ...core.types import Performative, Permission, Topic
from ...domain.geometry import manhattan
from .config import NegotiationConfig


class NegotiatingRobot(Robot):
    def __init__(self, *args, selfish: bool = False,
                 ncfg: Optional[NegotiationConfig] = None,
                 protocol: bool = False, ledger: Optional[Counter] = None, **kw) -> None:
        super().__init__(*args, **kw)
        self.ncfg = ncfg or NegotiationConfig()
        self.selfish = selfish
        self.protocol = protocol          # True: говорит с ChargerArbiter
        self.ledger = ledger              # такт -> число заряжающихся (физический R11)
        self._hold_left: Optional[int] = None
        self.idle_burned = 0.0
        self.hold_ticks = 0
        self.tel_sent = 0
        self.preempted_n = 0
        self.evicted_n = 0
        self._docked = False
        self._last_arrived = -10**9
        self._force_req = False
        self._cool_until = 0
        self._eta_wait: Optional[float] = None
        self._wait_stamp = 0

    # ------------------------------ цикл ------------------------------
    def act(self, now: int) -> None:
        if self.phase == Phase.BROKEN:
            return
        if self.phase != Phase.CHARGING:
            self._hold_left = None
        ic = self.env.cfg.idle_consume
        if ic > 0.0 and (self.phase in (Phase.IDLE, Phase.WAIT_CHARGE) or self._docked):
            self.battery -= ic
            self.idle_burned += ic
            if self.battery <= 0:
                self.break_down("battery_depleted")
                return
        super().act(now)

    def _decide(self, now: int) -> None:
        if self.protocol:
            if now < self._cool_until:
                return
            if self._force_req:
                self._force_req = False
                self._request_charge(now)
                return
        super()._decide(now)

    # ------------------------------ сообщения ------------------------------
    def on_message(self, msg) -> None:
        if self.phase == Phase.BROKEN:
            return
        if self.protocol:
            now, t = self.env.now, msg.topic
            if t == Topic.CHARGE_WAIT:
                if self.phase == Phase.WAIT_CHARGE:
                    self._eta_wait = float(msg.content.get("eta_wait", 0.0))
                    self._wait_stamp = now
                return
            if t == Topic.CHARGE_PREEMPT:
                if self.phase == Phase.CHARGING:
                    self.preempted_n += 1
                    self._release_slot(preempted=True)
                    self._force_req = True
                return
            if t == Topic.CHARGE_SANCTION:
                self._on_sanction(msg.content, now)
                return
        super().on_message(msg)

    def _on_sanction(self, p: dict, now: int) -> None:
        if p.get("evict") and self.phase == Phase.CHARGING:
            self.evicted_n += 1
            self._release_slot()
        elif p.get("kind") == "no_show" and self.phase == Phase.TO_CHARGER:
            self.station, self.phase, self._docked = None, Phase.IDLE, False
            self._cool_until = now + self.ncfg.req_retry

    def _on_grant(self, msg) -> None:
        if not self.protocol:
            return super()._on_grant(msg)
        c = msg.content
        go = bool(c.get("go", False))
        if self.phase == Phase.WAIT_CHARGE:
            self.station = (c["station_id"], tuple(c["pos"]))
            self._docked = False
            self.phase = Phase.TO_CHARGER
            self._eta_wait = None
            if self.pos == self.station[1]:
                self._dock(self.env.now)
        elif self.phase == Phase.TO_CHARGER and self.station is not None:
            if go and self._docked:
                self._docked = False
                self.phase = Phase.CHARGING
        elif self.phase == Phase.CHARGING:
            pass                                   # дубликат
        else:                                      # устаревший grant
            self.send(self.charger_manager_id, Performative.INFORM, Topic.CHARGE_RELEASE,
                      {"station_id": c.get("station_id")})

    # ------------------------------ заявка ------------------------------
    def _request_charge(self, now: int) -> None:
        if not self.protocol:
            return self._request_legacy(now)
        if not self.require(Permission.REQUEST_RESOURCE):
            return
        cfg = self.env.cfg
        self.phase, self.charge_requested_at = Phase.WAIT_CHARGE, now
        self._send_tel(now)                        # свежая телеметрия для проверки заявки
        st = min(self.env.world.stations, key=lambda s: manhattan(s.pos, self.pos))
        burn = self.speed * cfg.consume_per_cell
        shown = self.battery * (self.ncfg.selfish_understate if self.selfish else 1.0)
        self.send(self.charger_manager_id, Performative.REQUEST, Topic.CHARGE_REQUEST,
                  {"pos": self.pos, "queue_len": len(self.queue),
                   "battery": round(shown, 1), "cap": 100.0,
                   "burn": burn, "tburn": burn, "vburn": cfg.idle_consume,
                   "eta": float(math.ceil(manhattan(self.pos, st.pos) / self.speed)),
                   "need": max(0.0, cfg.charge_target - self.battery),
                   "slack": self._slack(now)},
                  conv=f"chg-{self.id}")

    def _request_legacy(self, now: int) -> None:
        if not self.selfish:
            return super()._request_charge(now)
        if not self.require(Permission.REQUEST_RESOURCE):
            return
        self.phase, self.charge_requested_at = Phase.WAIT_CHARGE, now
        shown = self.battery * self.ncfg.selfish_understate
        self.send(self.charger_manager_id, Performative.REQUEST, Topic.CHARGE_REQUEST,
                  {"pos": self.pos, "battery": round(shown, 1),
                   "queue_len": len(self.queue)},
                  conv=f"chg-{self.id}")

    def _slack(self, now: int) -> Optional[float]:
        tasks = ([self.current] if self.current else []) + self.queue
        ds = [getattr(t, "deadline", None) for t in tasks]
        ds = [d for d in ds if d is not None]
        if not ds:
            return None
        return min(ds) - Robot._backlog(self, now)[0]

    def _send_tel(self, now: int) -> None:
        self.tel_sent += 1
        self.send(self.charger_manager_id, Performative.INFORM, Topic.ROBOT_STATE,
                  {"battery": round(self.battery, 1), "phase": self.phase.value,
                   "pos": self.pos})

    def _heartbeat(self, now: int) -> None:
        super()._heartbeat(now)
        if self.protocol:
            self._send_tel(now)

    def _backlog(self, now: int):
        t, pos, dist = super()._backlog(now)
        if self.protocol and self.phase == Phase.WAIT_CHARGE and self._eta_wait is not None:
            t += max(0.0, self._eta_wait - (now - self._wait_stamp)) - 5.0
        return t, pos, dist

    # ------------------------------ дорога и стыковка ------------------------------
    def _advance(self, now: int) -> None:
        if not (self.protocol and self.phase == Phase.TO_CHARGER and self.station):
            return super()._advance(now)
        if self._docked:
            if now - self._last_arrived >= 2:
                self._send_arrived(now)
            return
        arrived = self._move_towards(self.station[1])
        if self.phase == Phase.BROKEN or not arrived:
            return
        self._dock(now)

    def _dock(self, now: int) -> None:
        self._docked = True
        self._send_arrived(now)

    def _send_arrived(self, now: int) -> None:
        self._last_arrived = now
        self.send(self.charger_manager_id, Performative.INFORM, Topic.CHARGE_ARRIVED,
                  {"station_id": self.station[0]})

    # ------------------------------ зарядка и эгоизм ------------------------------
    def _charge(self) -> None:
        if self.ledger is not None:
            self.ledger[self.env.now] += 1
        if not self.selfish:
            return super()._charge()
        cfg = self.env.cfg
        if self._hold_left is None:
            self.battery = min(100.0, self.battery + cfg.charge_rate)
            self.charge_ticks += 1
            if self.battery >= cfg.charge_target:
                if self.ncfg.selfish_hold <= 0:
                    self._release_slot()
                else:
                    self._hold_left = self.ncfg.selfish_hold
            return
        self.hold_ticks += 1
        self._hold_left -= 1
        if self._hold_left <= 0:
            self._release_slot()

    def _release_slot(self, preempted: bool = False) -> None:
        content = {"station_id": self.station[0] if self.station else None}
        if preempted:
            content["preempted"] = True
        self.send(self.charger_manager_id, Performative.INFORM, Topic.CHARGE_RELEASE,
                  content)
        self.station, self.phase = None, Phase.IDLE
        self._hold_left = None
        self._docked = False


class RobotFactory:
    """Фабрика для build_system(robot_factory=...). Эгоисты: RNG seed+3."""

    def __init__(self, seed: int, ncfg: Optional[NegotiationConfig] = None,
                 protocol: bool = False) -> None:
        self.ncfg = ncfg or NegotiationConfig()
        self.protocol = protocol
        self._rng = random.Random(seed + 3)
        self.selfish_ids: List = []
        self.ledger: Counter = Counter()

    def __call__(self, *args, **kw) -> NegotiatingRobot:
        selfish = self._rng.random() < self.ncfg.selfish_frac
        robot = NegotiatingRobot(*args, selfish=selfish, ncfg=self.ncfg,
                                 protocol=self.protocol, ledger=self.ledger, **kw)
        if selfish:
            self.selfish_ids.append(robot.id)
        return robot

    def physical_r11(self, capacity: int) -> int:
        """Робото-такты сверх ёмкости (по факту зарядки, независимо от арбитра)."""
        return sum(max(0, n - capacity) for n in self.ledger.values())