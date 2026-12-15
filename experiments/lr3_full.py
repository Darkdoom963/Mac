"""ЛР3, полная МАС (v2): прогон условия -> строка метрик; сводка по сидам.

Условия: none, fcfs, priority, full, full-norep, full-nopreempt, full-noverify, full-nosanc
и варианты с суффиксом -nolook (без предвыдачи): fcfs-nolook, full-nolook.
Калибровочные сиды (<100) по умолчанию; серия (>=200) только с --series.
"""
from __future__ import annotations
import argparse
import csv
import math
import time
from collections import Counter, defaultdict
from dataclasses import replace
from pathlib import Path
from statistics import mean

from ..agents.robot import Phase
from ..config import ScenarioConfig
from ..mechanisms.negotiation.conditions import build_condition
from ..mechanisms.negotiation.config import NegotiationConfig
from ..mechanisms.negotiation.constraints import install_neg_constraints
from ..mechanisms.negotiation.probe import NegProbe
from ..sim.simulation import Simulation

DEFAULT_CONDS = ["none", "fcfs-nolook", "fcfs", "priority", "full", "full-nolook",
                 "full-norep", "full-nopreempt", "full-noverify", "full-nosanc"]


def _num(rid):
    return int(str(rid).rsplit("_", 1)[1])


def _core(mgr):
    for name in ("core", "_core"):
        c = getattr(mgr, name, None)
        if c is not None:
            return c
    return None


def _selfish(rid, r, rf):
    v = getattr(r, "selfish", None)
    if v is not None:
        return bool(v)
    ids = getattr(rf, "selfish_ids", ())
    return rid in ids or _num(rid) in ids


def _pct(xs, q):
    if not xs:
        return 0.0
    s = sorted(xs)
    k = max(min(len(s) - 1, int(math.ceil(q * len(s))) - 1), 0)
    return float(s[k])

def execute(cond, seed, n=10, lam=0.15, T=1500, cpc=0.8, idle=0.01, frac=0.25,
            loss=0.0, ncfg_kw=None, extra_injectors=None):
    """Один прогон; возвращает объекты (для диагностики) и время."""
    base, look = cond, True
    if cond.endswith("-nolook"):
        base, look = cond[: -len("-nolook")], False
        assert base != "none", "-nolook не имеет смысла для none"
    cfg = ScenarioConfig(seed=seed, n_robots=n, n_tasks=int(lam * T), arrival_rate=lam,
                         max_ticks=T, charger_capacity=1, consume_per_cell=cpc,
                         idle_consume=idle, loss_prob=loss)
    ncfg = replace(NegotiationConfig(), selfish_frac=frac, lookahead=look, **(ncfg_kw or {}))
    system, rf = build_condition(cfg, base, ncfg)
    install_neg_constraints(system)
    cap = cfg.n_chargers * cfg.charger_capacity
    hold_bound = math.ceil(100.0 / cfg.charge_rate) + ncfg.lease_margin + ncfg.watchdog
    probe = NegProbe(capacity=cap, wait_bound=ncfg.max_wait_bound, hold_bound=hold_bound,
                     rep_min=ncfg.rep_min)
    t0 = time.perf_counter()
    m = Simulation(cfg, injectors=[probe] + list(extra_injectors or []),
                   system=system).run()
    sec = time.perf_counter() - t0
    probe.close(probe.n)
    return dict(system=system, rf=rf, probe=probe, m=m, cfg=cfg, ncfg=ncfg, cap=cap, sec=sec)

def run_one(cond, seed, n=10, lam=0.15, T=1500, cpc=0.8, idle=0.01, frac=0.25,
            ncfg_kw=None, loss=0.0, extra_injectors=None, keep=None):
    ex = execute(cond, seed, n, lam, T, cpc, idle, frac, loss, ncfg_kw, extra_injectors)
    if keep is not None:
        keep.update(ex)
    system, rf, probe, m = ex["system"], ex["rf"], ex["probe"], ex["m"]
    cap, sec = ex["cap"], ex["sec"]

    rb = system.robots
    sel = {rid: _selfish(rid, r, rf) for rid, r in rb.items()}

    def pool(flag, cens):
        xs = [w for rid, ws in probe.waits.items() if sel[rid] == flag for w in ws]
        if cens:
            xs += [w for rid, ws in probe.cens.items() if sel[rid] == flag for w in ws]
        return xs

    def adv(cens):
        h, s = pool(False, cens), pool(True, cens)
        if not h or not s:
            return None
        ms = mean(s)
        return mean(h) / ms if ms > 0 else None

    core = _core(system.charger_manager)
    st = dict(core.stats) if core is not None else {}
    mon = Counter(v["constraint"] for v in system.monitor.violations)

    def mon_(name):
        if core is None and name.startswith("R"):
            return None                    # у none инварианты арбитра не проверяются
        return mon.get(name, 0)

    sanc_total = sanc_sel = 0
    if core is not None:
        for k, c in core.sanc_by_rid.items():
            sanc_total += c
            if sel.get(f"robot_{int(k)}", False):
                sanc_sel += c

    dp = probe.death_phase
    deaths = sum(r.phase == Phase.BROKEN for r in rb.values())
    d_work = dp["TO_PICKUP"] + dp["TO_DROPOFF"]
    d_tochg, d_wait, d_idle = dp["TO_CHARGER"], dp["WAIT_CHARGE"], dp["IDLE"]
    d_seen = sum(dp.values())

    bt = m.get("by_topic") or {}
    charge_msgs = sum(v for k, v in bt.items() if "CHARGE" in str(k).upper())

    w_all = [w for ws in probe.waits.values() for w in ws]
    hold = sum(getattr(r, "hold_ticks", 0) for r in rb.values())
    tel = sum(getattr(r, "tel_sent", 0) for r in rb.values())
    ctrl = (m.get("messages_sent") or 0) - tel
    done = m.get("tasks_done") or 0
    met = m.get("deadline_met_ratio") or 0.0
    nt = max(probe.n, 1)
    busy = probe.busy
    return dict(
        cond=cond, frac=frac, seed=seed, n=len(rb), lam=lam, idle=idle, loss=loss,
        n_selfish=sum(sel.values()), ticks=probe.n,
        deaths=deaths, deaths_in_queue=sum(1 for rid in probe.cens if probe.cens[rid]),
        d_work=d_work, d_tochg=d_tochg, d_wait=d_wait, d_idle=d_idle,
        d_other=d_seen - d_work - d_tochg - d_wait - d_idle, d_unseen=deaths - d_seen,
        dead_frac=probe.dead_ticks / (len(rb) * nt),
        done=done, met=met, miss=1.0 - met, jain=m.get("fairness_jain_tasks"),
        wait_mean=mean(w_all) if w_all else 0.0, wait_p95=_pct(w_all, 0.95),
        wait_max=max(w_all) if w_all else 0, n_waits=len(w_all),
        slot_util=busy / nt,
        util_dem=busy / (busy + probe.demand_idle) if (busy + probe.demand_idle) else None,
        useful_rate=max(busy - hold, 0) / nt,
        hold_share=hold / busy if busy else 0.0,
        starve_share=probe.demand_idle / nt, ghost_share=probe.ghost / nt,
        selfish_adv=adv(False), selfish_adv_cens=adv(True),
        sanctions=st.get("sanction_no_show", 0) + st.get("sanction_overstay", 0),
        sanc_total=sanc_total, sanc_selfish=sanc_sel,
        false_claims=st.get("false_claim", 0), preempts=st.get("preemptions", 0),
        pregrants=st.get("pregrants", 0),
        ctrl_msgs=ctrl, tel_msgs=tel, ctrl_per_task=ctrl / max(done, 1),
        charge_msgs=charge_msgs, charge_per_task=charge_msgs / max(done, 1),
        blocked=m.get("messages_blocked") or 0,
        viol_R11_phys=probe.v11, viol_R12_phys=probe.v12, viol_R13_phys=probe.v13,
        viol_R14_state=probe.v14 if core is not None else None,
        robot_ticks_over=rf.physical_r11(cap), max_charging=probe.max_charging,
        mon_deadline=mon_("deadline"), mon_charger_capacity=mon_("charger_capacity"),
        mon_R11=mon_("R11"), mon_R12=mon_("R12"), mon_R13=mon_("R13"), mon_R14=mon_("R14"),
        abandoned=probe.abandoned, open_end=len(probe.open_end), sec=sec,
    )


def _A(rows, key):
    xs = [r[key] for r in rows if r[key] is not None]
    return mean(xs) if xs else float("nan")


def _S(rows, key):
    xs = [r[key] for r in rows if r[key] is not None]
    return str(int(sum(xs))) if xs else "-"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=10)
    ap.add_argument("--lam", type=float, default=0.15)
    ap.add_argument("--T", type=int, default=1500)
    ap.add_argument("--cpc", type=float, default=0.8)
    ap.add_argument("--idle", type=float, default=0.01)
    ap.add_argument("--loss", type=float, default=0.0, help="loss_prob шины")
    ap.add_argument("--fracs", type=float, nargs="+", default=[0.0, 0.25])
    ap.add_argument("--seeds", type=int, nargs="+", default=list(range(10)))
    ap.add_argument("--conds", nargs="+", default=DEFAULT_CONDS)
    ap.add_argument("--series", action="store_true", help="разрешить сиды >=200")
    ap.add_argument("--out", default=None, help="путь для raw csv")
    a = ap.parse_args()
    if a.series:
        assert min(a.seeds) >= 200, "серия - только сиды >= 200"
    else:
        assert max(a.seeds) < 100, "без --series только калибровочные сиды (<100)"

    rows = []
    groups = defaultdict(list)
    for frac in a.fracs:
        for cond in a.conds:
            for s in a.seeds:
                r = run_one(cond, s, a.n, a.lam, a.T, a.cpc, a.idle, frac, loss=a.loss)
                rows.append(r)
                groups[(frac, cond)].append(r)

    print(f"loss={a.loss} n={a.n} lam={a.lam} idle={a.idle} seeds={a.seeds}")
    print("A: frac cond deaths dead_fr done miss wait wait95 jain slot util_dem useful "
          "hold starve ghost sec")
    for (frac, cond), g in groups.items():
        print(f"{frac:.2f} {cond} {_A(g,'deaths'):.2f} {_A(g,'dead_frac'):.3f} "
              f"{_A(g,'done'):.1f} {_A(g,'miss'):.3f} {_A(g,'wait_mean'):.1f} "
              f"{_A(g,'wait_p95'):.0f} {_A(g,'jain'):.3f} {_A(g,'slot_util'):.3f} "
              f"{_A(g,'util_dem'):.3f} {_A(g,'useful_rate'):.3f} {_A(g,'hold_share'):.3f} "
              f"{_A(g,'starve_share'):.3f} {_A(g,'ghost_share'):.3f} {_A(g,'sec'):.2f}")
    print()
    print("B: frac cond n_sf adv adv_cens n_adv sanc ssh_pool sf_share fclaim preempt "
          "pregr ctrl_task chg_task")
    for (frac, cond), g in groups.items():
        st = sum(r["sanc_total"] for r in g)
        ss = sum(r["sanc_selfish"] for r in g)
        ssh = f"{ss / st:.3f}" if st else "-"
        sfs = sum(r["n_selfish"] for r in g) / max(sum(r["n"] for r in g), 1)
        n_adv = sum(r["selfish_adv_cens"] is not None for r in g)
        print(f"{frac:.2f} {cond} {_A(g,'n_selfish'):.1f} {_A(g,'selfish_adv'):.2f} "
              f"{_A(g,'selfish_adv_cens'):.2f} {n_adv} {_A(g,'sanctions'):.1f} {ssh} "
              f"{sfs:.3f} {_A(g,'false_claims'):.1f} {_A(g,'preempts'):.1f} "
              f"{_A(g,'pregrants'):.1f} {_A(g,'ctrl_per_task'):.1f} "
              f"{_A(g,'charge_per_task'):.1f}")
    print()
    print("C: frac cond deaths d_work d_tochg d_wait d_idle d_other d_unseen d_inq | "
          "v11p v12p v13p v14s led11 | m11 m12 m13 m14 mdl mcap")
    for (frac, cond), g in groups.items():
        print(f"{frac:.2f} {cond} {_A(g,'deaths'):.2f} {_A(g,'d_work'):.2f} "
              f"{_A(g,'d_tochg'):.2f} {_A(g,'d_wait'):.2f} {_A(g,'d_idle'):.2f} "
              f"{_A(g,'d_other'):.2f} {_A(g,'d_unseen'):.2f} {_A(g,'deaths_in_queue'):.2f} | "
              f"{_S(g,'viol_R11_phys')} {_S(g,'viol_R12_phys')} {_S(g,'viol_R13_phys')} "
              f"{_S(g,'viol_R14_state')} {_S(g,'robot_ticks_over')} | "
              f"{_S(g,'mon_R11')} {_S(g,'mon_R12')} {_S(g,'mon_R13')} {_S(g,'mon_R14')} "
              f"{_A(g,'mon_deadline'):.1f} {_S(g,'mon_charger_capacity')}")
    if a.out:
        p = Path(a.out)
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
        print("raw ->", p)


if __name__ == "__main__":
    main()