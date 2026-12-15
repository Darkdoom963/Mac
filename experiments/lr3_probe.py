"""Зонд полной МАС (B2/B5): смерти и время прогона условия none при разных idle_consume."""
from __future__ import annotations

import argparse
import time
from dataclasses import replace
from statistics import mean

from ..agents.robot import Phase
from ..config import ScenarioConfig
from ..mechanisms.negotiation.config import NegotiationConfig
from ..mechanisms.negotiation.neg_robot import RobotFactory
from ..sim.builder import build_system
from ..sim.simulation import Simulation


def one(n, lam, T, idle, frac, seed, cpc):
    cfg = ScenarioConfig(seed=seed, n_robots=n, n_tasks=int(lam * T), arrival_rate=lam,
                         max_ticks=T, charger_capacity=1, consume_per_cell=cpc,
                         idle_consume=idle)
    ncfg = replace(NegotiationConfig(), selfish_frac=frac)
    system = build_system(cfg, robot_factory=RobotFactory(seed, ncfg))
    sim = Simulation(cfg, system=system)
    t0 = time.perf_counter()
    m = sim.run()
    dt = time.perf_counter() - t0
    rb = list(system.robots.values())
    return {
        "deaths": sum(r.phase == Phase.BROKEN for r in rb),
        "selfish": sum(r.selfish for r in rb),
        "done": m.get("tasks_done") or 0,
        "met": m.get("deadline_met_ratio") or 0.0,
        "wait": m.get("charge_wait_mean") or 0.0,
        "grants": m.get("charge_grants") or 0,
        "msgs": m.get("messages_sent") or 0,
        "sec": dt,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=10)
    ap.add_argument("--lam", type=float, default=0.15)
    ap.add_argument("--T", type=int, default=1500)
    ap.add_argument("--cpc", type=float, default=0.8)
    ap.add_argument("--frac", type=float, default=0.25)
    ap.add_argument("--idle", type=float, nargs="+",
                    default=[0.0, 0.01, 0.02, 0.03, 0.05, 0.07])
    ap.add_argument("--seeds", type=int, nargs="+", default=list(range(10)))
    ap.add_argument("--rows", action="store_true")
    a = ap.parse_args()
    if a.rows:
        print("idle seed deaths selfish done met wait grants msgs sec")
    print("AGG idle deaths_mean deaths_max extinct done_mean met_mean wait_mean "
          "grants_mean msgs_mean sec_mean")
    for idle in a.idle:
        rs = []
        for sd in a.seeds:
            r = one(a.n, a.lam, a.T, idle, a.frac, sd, a.cpc)
            rs.append(r)
            if a.rows:
                print(f"{idle:.2f} {sd} {r['deaths']} {r['selfish']} {r['done']} "
                      f"{r['met']:.3f} {r['wait']:.1f} {r['grants']} {r['msgs']} "
                      f"{r['sec']:.2f}")
        ext = sum(r["deaths"] >= a.n for r in rs)
        print(f"AGG {idle:.2f} {mean(r['deaths'] for r in rs):.2f} "
              f"{max(r['deaths'] for r in rs)} {ext} "
              f"{mean(r['done'] for r in rs):.1f} {mean(r['met'] for r in rs):.3f} "
              f"{mean(r['wait'] for r in rs):.1f} {mean(r['grants'] for r in rs):.1f} "
              f"{mean(r['msgs'] for r in rs):.0f} {mean(r['sec'] for r in rs):.2f}")


if __name__ == "__main__":
    main()