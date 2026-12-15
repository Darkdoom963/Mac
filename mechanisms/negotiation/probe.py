"""Физический пробник ЛР3 (injector), v2.

Смотрит на фазы роботов и занятость слота, не на сообщения: считает одинаково для всех
условий и не зависит от потерь шины. on_tick вызывается в начале такта, поэтому видит
состояние после предыдущего такта. R14 проверяется по состоянию книги репутации ядра
(это проверка значений, а не независимое физическое наблюдение).
"""
from __future__ import annotations
from collections import Counter, defaultdict
from ...agents.robot import Phase
from ...faults.injectors import FaultInjector


class NegProbe(FaultInjector):
    name = "neg_probe"

    def __init__(self, capacity: int = 1, wait_bound: int = 400, hold_bound: int = 64,
                 rep_min: float = 0.2) -> None:
        self.capacity = capacity
        self.wait_bound = wait_bound
        self.hold_bound = hold_bound
        self.rep_min = rep_min
        self.n = 0
        self.busy = 0
        self.demand_idle = 0
        self.ghost = 0
        self.dead_ticks = 0
        self.v11 = 0
        self.v12 = 0
        self.v13 = 0
        self.v14 = 0                    # такты, когда репутация вне [rep_min, 1]
        self.max_charging = 0
        self.streak = defaultdict(int)
        self.ep = {}
        self.waits = defaultdict(list)
        self.cens = defaultdict(list)
        self.abandoned = 0
        self.open_end = {}
        self.last_phase = {}
        self.death_phase = Counter()    # фаза за такт до смерти
        self.death_t = {}

    def on_tick(self, system, now):
        self.n += 1
        charging = queued = 0
        v12 = v13 = False
        for rid, r in system.robots.items():
            ph = r.phase
            if ph == Phase.BROKEN:
                if rid not in self.death_t:
                    self.death_t[rid] = now
                    self.death_phase[self.last_phase.get(rid, "?")] += 1
                self.dead_ticks += 1
                s = self.ep.pop(rid, None)
                if s is not None:
                    self.cens[rid].append(now - s)
                self.streak[rid] = 0
                continue
            self.last_phase[rid] = ph.name
            if ph == Phase.CHARGING:
                charging += 1
                self.streak[rid] += 1
                if self.streak[rid] > self.hold_bound:
                    v12 = True
                s = self.ep.pop(rid, None)
                if s is not None:
                    self.waits[rid].append(now - s)
                continue
            self.streak[rid] = 0
            if ph in (Phase.WAIT_CHARGE, Phase.TO_CHARGER):
                queued += 1
                s = self.ep.setdefault(rid, now)
                if now - s > self.wait_bound:
                    v13 = True
            else:
                if self.ep.pop(rid, None) is not None:
                    self.abandoned += 1
        if charging > self.capacity:
            self.v11 += 1
        self.max_charging = max(self.max_charging, charging)
        if charging:
            self.busy += 1
        elif queued:
            self.demand_idle += 1
        self.v12 += v12
        self.v13 += v13

        mgr = system.charger_manager
        occ = getattr(mgr, "occupancy", None) or {}
        ghost = False
        for holders in occ.values():
            for rid in holders:
                r = system.robots.get(rid)
                if r is not None and r.phase == Phase.BROKEN:
                    ghost = True
        self.ghost += ghost

        core = getattr(mgr, "core", None)
        rep = getattr(core, "rep", None) if core is not None else None
        if rep is not None:
            bad = False
            for rid in system.robots:
                try:
                    v = rep.get(int(str(rid).rsplit("_", 1)[1]))
                except (ValueError, IndexError):
                    continue
                if v < self.rep_min - 1e-9 or v > 1.0 + 1e-9:
                    bad = True
            self.v14 += bad

    def close(self, now):
        for rid, s in self.ep.items():
            self.open_end[rid] = now - s