"""Арбитр ЛР3 для полной МАС: обёртка ChargingArbiterCore над шиной сообщений."""
from __future__ import annotations

from dataclasses import replace
from typing import Dict, List, Optional

from ...agents.charger_manager import ChargerManager
from ...core.types import Performative, Permission, Topic
from .config import NegotiationConfig
from .core import ChargingArbiterCore
from .policy import make_policy
from .types import ChargeTopic as T, Out


def neg_config(cfg, base: Optional[NegotiationConfig] = None) -> NegotiationConfig:
    """Единицы полной МАС. Остальные параметры - как откалиброваны в микромире."""
    base = base or NegotiationConfig()
    return replace(base,
                   n_slots=cfg.n_chargers * cfg.charger_capacity,
                   charge_rate=cfg.charge_rate,
                   soc_target=cfg.charge_target / 100.0,
                   alive_timeout=cfg.heartbeat_period * cfg.liveness_factor,
                   req_retry=cfg.charge_retry_ticks,
                   verify_tol=0.05)


class ChargerArbiter(ChargerManager):
    """Расширение роли ChargerManager (роль и id те же)."""

    def __init__(self, agent_id, env, monitor_id: Optional[str] = None,
                 policy: str = "fcfs", ncfg: Optional[NegotiationConfig] = None) -> None:
        super().__init__(agent_id, env, monitor_id)
        self.policy_name = policy
        self.ncfg = ncfg if ncfg is not None else neg_config(env.cfg)
        self.core = ChargingArbiterCore(make_policy(policy, self.ncfg), self.ncfg)
        self._slot_station: List[str] = [sid for sid, s in self.stations.items()
                                         for _ in range(s.capacity)]
        if len(self._slot_station) != self.ncfg.n_slots:
            raise ValueError(f"n_slots={self.ncfg.n_slots}, а слотов на станциях "
                             f"{len(self._slot_station)}")
        self._docked_at: Dict[int, int] = {}
        self._go_seen: Dict[int, int] = {}
        self._synced = 0
        self.tel_recv = 0

    @staticmethod
    def _rid(sender) -> int:
        return int(str(sender).rsplit("_", 1)[1])

    # ============================ сообщения ============================
    def on_message(self, msg) -> None:
        now, topic = self.env.now, msg.topic
        rid = self._rid(msg.sender)
        if topic == Topic.ROBOT_STATE:
            self.tel_recv += 1
            self.core.observe(rid, now, float(msg.content["battery"]), False)
        elif topic == Topic.CHARGE_REQUEST:
            self._emit(self.core.on_message(T.REQUEST, rid, msg.content, now))
        elif topic == Topic.CHARGE_ARRIVED:
            self._docked_at[rid] = now
            self.core.on_message(T.ARRIVED, rid, {}, now)
            s = self.core._slot_of(rid)
            if s is not None and s.holder == rid:
                self._send_go(rid, s)
        elif topic == Topic.CHARGE_RELEASE:
            self._docked_at.pop(rid, None)
            self._emit(self.core.on_message(T.RELEASE, rid, msg.content, now))
        self._sync_waits()

    # ============================== такт ==============================
    def act(self, now: int) -> None:
        self._emit(self.core.tick(now))
        for s in self.core.slots:                  # «следующий» уже у станции: сразу пускаем
            rid = s.reserved_for
            if rid is not None and now - self._docked_at.get(rid, -99) <= 3:
                self.core.on_message(T.ARRIVED, rid, {}, now)
                if s.holder == rid:
                    self._send_go(rid, s)
        self._sync_waits()
        self._mirror()
        viol = self.core.invariant_violations(now)
        if viol:
            self.audit("neg_invariant", codes=sorted({v.split(":")[0] for v in viol}),
                       n=len(viol))

    # ============================ служебное ============================
    def _emit(self, outs: List[Out]) -> None:
        if outs and not self.require(Permission.ALLOCATE_RESOURCE):
            return
        for o in outs:
            p = dict(o.payload)
            if o.topic == T.GRANT:
                sid = self._slot_station[p["slot"]]
                p.update(station_id=sid, pos=self.stations[sid].pos, go=False)
            elif o.topic == T.SANCTION:
                self._docked_at.pop(o.rid, None)
            self.send(f"robot_{o.rid}", Performative.INFORM, o.topic.value, p)

    def _send_go(self, rid: int, s) -> None:
        sid = self._slot_station[s.sid]
        self.send(f"robot_{rid}", Performative.INFORM, Topic.CHARGE_GRANT,
                  {"slot": s.sid, "lease": s.lease_ticks, "deadline": s.lease_end,
                   "station_id": sid, "pos": self.stations[sid].pos, "go": True})
        if self._go_seen.get(rid) != s.charging_since:
            self._go_seen[rid] = s.charging_since
            self.audit("charge_grant", robot=f"robot_{rid}", station=sid,
                       occupancy=sum(1 for x in self.core.slots if x.holder is not None),
                       capacity=len(self.core.slots))

    def _sync_waits(self) -> None:
        new = self.core.wait_times[self._synced:]
        self.wait_times.extend(int(w) for w in new)
        self._synced = len(self.core.wait_times)

    def _mirror(self) -> None:
        for sid in self.occupancy:
            self.occupancy[sid] = {}
        for s in self.core.slots:
            if s.holder is not None:
                self.occupancy[self._slot_station[s.sid]][f"robot_{s.holder}"] = s.lease_end