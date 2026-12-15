"""B3: none/fcfs/priority/full на полной МАС, сиды 0-9 (калибровочные).
--nolook: дополнительно прогоняет арбитражные условия без предвыдачи (диагностика)."""
from __future__ import annotations
import argparse
import time
from dataclasses import replace
from statistics import mean
from ..agents.robot import Phase
from ..config import ScenarioConfig
from ..mechanisms.negotiation.conditions import build_condition
from ..mechanisms.negotiation.config import NegotiationConfig
from ..sim.simulation import Simulation


def _pregrants(system) -> int:
    """Число предвыдач ядра арбитра; -1, если ядро не найдено (у none его нет -> 0)."""
    mgr = system.charger_manager
    for name in ("core", "_core"):
        core = getattr(mgr, name, None)
        if core is not None:
            return int(core.stats.get("pregrants", 0))
    return 0 if type(mgr).__name__ == "ChargerManager" else -1


def one(cond, frac, seed, n, lam, T, cpc, idle, look=True):
    cfg = ScenarioConfig(seed=seed, n_robots=n, n_tasks=int(lam * T), arrival_rate=lam,
                         max_ticks=T, charger_capacity=1, consume_per_cell=cpc,
                         idle_consume=idle)
    ncfg = replace(NegotiationConfig(), selfish_frac=frac, lookahead=look)
    system, rf = build_condition(cfg, cond, ncfg)
    t0 = time.perf_counter()
    m = Simulation(cfg, system=system).run()
    dt = time.perf_counter() - t0
    rb = list(system.robots.values())
    return {
        "deaths": sum(r.phase == Phase.BROKEN for r in rb),
        "done": m.get("tasks_done") or 0,
        "met": m.get("deadline_met_ratio") or 0.0,
        "wait": m.get("charge_wait_mean") or 0.0,
        "grants": m.get("charge_grants") or 0,
        "blocked": m.get("messages_blocked") or 0,
        "msgs": m.get("messages_sent") or 0,
        "tel": sum(r.tel_sent for r in rb),
        "r11": rf.physical_r11(cfg.n_chargers * cfg.charger_capacity),
        "hold": sum(r.hold_ticks for r in rb),
        "pre": _pregrants(system),
        "sec": dt,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=10)
    ap.add_argument("--lam", type=float, default=0.15)
    ap.add_argument("--T", type=int, default=1500)
    ap.add_argument("--cpc", type=float, default=0.8)
    ap.add_argument("--idle", type=float, default=0.01)
    ap.add_argument("--seeds", type=int, nargs="+", default=list(range(10)))
    ap.add_argument("--conds", nargs="+", default=["none", "fcfs", "priority", "full"])
    ap.add_argument("--nolook", action="store_true",
                    help="добавить строки cond/nolook (lookahead=False) для арбитражных условий")
    a = ap.parse_args()
    assert max(a.seeds) < 100, "B3 - только калибровочные сиды"
    print("frac cond deaths done met wait grants blocked ctrl_msgs tel r11 hold pre sec")
    agg = {}
    for frac in (0.0, 0.25):
        variants = [(c, True) for c in a.conds]
        if a.nolook:
            variants += [(c, False) for c in a.conds if c != "none"]
        for cond, look in variants:
            rs = [one(cond, frac, s, a.n, a.lam, a.T, a.cpc, a.idle, look) for s in a.seeds]
            g = lambda k: mean(r[k] for r in rs)
            label = cond if look else cond + "/nolook"
            agg[(frac, label)] = (g("done"), g("met"), g("deaths"))
            print(f"{frac:.2f} {label} {g('deaths'):.2f} {g('done'):.1f} {g('met'):.3f} "
                  f"{g('wait'):.1f} {g('grants'):.1f} {sum(r['blocked'] for r in rs)} "
                  f"{mean(r['msgs'] - r['tel'] for r in rs):.0f} {g('tel'):.0f} "
                  f"{sum(r['r11'] for r in rs)} {g('hold'):.0f} {g('pre'):.1f} {g('sec'):.2f}")
    if ("fcfs" in a.conds) and ("none" in a.conds):
        dn, mn, kn = agg[(0.0, "none")]
        df, mf, kf = agg[(0.0, "fcfs")]
        print("CHECK fcfs~none (frac=0): done within 10%:", abs(df - dn) <= 0.10 * dn,
              "| met within 0.05:", abs(mf - mn) <= 0.05,
              "| deaths <= none+1:", kf <= kn + 1)
        if a.nolook:
            dl, ml, kl = agg[(0.0, "fcfs/nolook")]
            print("DIAG fcfs/nolook~none (frac=0): done within 10%:", abs(dl - dn) <= 0.10 * dn,
                  "| met within 0.05:", abs(ml - mn) <= 0.05,
                  "| deaths <= none+1:", kl <= kn + 1)


if __name__ == "__main__":
    main()