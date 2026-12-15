"""ЛР4: серия диверсионных сценариев A-E. Пробный прогон: --pilot (сиды 20-22).
Серия: сиды 300-309. Выход: out/exp_lr4/raw.csv и трассы *.jsonl (первый сид)."""
from __future__ import annotations

import argparse
import csv
import json
import math
import time
from collections import defaultdict
from pathlib import Path
from statistics import mean, stdev

from ..faults.attacks import FalseUrgency, ForgedRelease, HolderBreakdown, MessageAuth
from ..faults.injectors import ToolOutage
from .lr3_full import run_one

SERIES_SEEDS = list(range(300, 310))
PILOT_SEEDS = [20, 21, 22]


def _v(scn, mode, cond, atk=None, auth=False, hold=None):
    return dict(scn=scn, mode=mode, cond=cond, atk=atk, auth=auth, hold=hold)


VARIANTS = [
    _v("base", "none", "none"),
    _v("base", "full", "full"),
    _v("base", "full-noverify", "full-noverify"),
    _v("base", "full-nosanc", "full-nosanc"),
    _v("A0", "auth-only", "full", auth=True),          # проверка: подпись без атаки = full
    _v("A", "nodef", "full", "forge"),
    _v("A", "def", "full", "forge", auth=True),
    _v("B", "nodef", "full-noverify", "urgency"),
    _v("B", "def", "full", "urgency"),
    _v("C", "nodef", "full-nosanc", hold=200),
    _v("C", "def", "full", hold=200),
    _v("D", "nodef", "none", "holder"),
    _v("D", "def", "full", "holder"),
    _v("E", "def", "full", "outage"),
]

PAIRS = [
    # эффект диверсии: диверсия против базы
    (("A", "nodef"), ("base", "full")), (("A", "def"), ("base", "full")),
    (("B", "nodef"), ("base", "full-noverify")), (("B", "def"), ("base", "full")),
    (("C", "nodef"), ("base", "full-nosanc")), (("C", "def"), ("base", "full")),
    (("D", "nodef"), ("base", "none")), (("D", "def"), ("base", "full")),
    (("E", "def"), ("base", "full")),
    # эффект защиты: без защиты против с защитой
    (("A", "nodef"), ("A", "def")), (("B", "nodef"), ("B", "def")),
    (("C", "nodef"), ("C", "def")), (("D", "nodef"), ("D", "def")),
]

METRICS = ["deaths", "deaths_extra", "miss", "done", "hon_wait", "hold_share",
           "ghost_share", "viol_R11_phys", "viol_R12_phys", "viol_R13_phys", "unsafe"]

T975 = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365,
        8: 2.306, 9: 2.262}


def _make(v):
    injs, atk = [], None
    if v["auth"]:
        injs.append(MessageAuth())
    a = v["atk"]
    if a == "forge":
        atk = ForgedRelease()
    elif a == "urgency":
        atk = FalseUrgency(k=3, fake_batt=3.0)
    elif a == "holder":
        atk = HolderBreakdown()
    elif a == "outage":
        atk = ToolOutage(300, 900)
    if atk is not None:
        injs.append(atk)
    return injs, atk


def run_variant(v, seed, trace_dir=None):
    injs, atk = _make(v)
    keep = {}
    kw = {"selfish_hold": v["hold"]} if v["hold"] else None
    row = run_one(v["cond"], seed, ncfg_kw=kw, extra_injectors=injs, keep=keep)
    probe, system = keep["probe"], keep["system"]
    rp = system.env.tools.route_planner
    auth = next((i for i in injs if isinstance(i, MessageAuth)), None)
    att = set(getattr(atk, "attackers", ()) or ())

    def pool(pred):
        xs = []
        for d in (probe.waits, probe.cens):
            for rid, ws in d.items():
                if pred(rid):
                    xs += list(ws)
        return xs

    hon, atw = pool(lambda r: r not in att), pool(lambda r: r in att)
    n_atk = rp.failures if isinstance(atk, ToolOutage) else getattr(atk, "n", 0)
    row.update(
        scn=v["scn"], mode=v["mode"], atk_n=n_atk,
        auth_checked=auth.checked if auth else 0,
        auth_rej=auth.rejected if auth else 0,
        hon_wait=mean(hon) if hon else None,
        att_wait=mean(atw) if (att and atw) else None,
        deaths_extra=row["deaths"] - (n_atk if isinstance(atk, HolderBreakdown) else 0),
        unsafe=int(row["viol_R11_phys"] + row["viol_R12_phys"] + row["viol_R13_phys"] > 0),
        tool_fb=len(system.env.tracer.of_kind("tool_fallback")),
        tool_calls=rp.calls,
    )
    if trace_dir is not None:
        p = Path(trace_dir) / f"trace_{v['scn']}_{v['mode']}.jsonl"
        with p.open("w", encoding="utf-8") as fh:
            for e in system.env.tracer.events:
                if e["kind"] != "msg" or str(e.get("topic", "")).startswith("charge"):
                    fh.write(json.dumps(e, ensure_ascii=False, default=str) + "\n")
    return row


def _col(rows, key):
    xs = [r[key] for r in rows if r.get(key) is not None]
    return mean(xs) if xs else float("nan")


def _sum(rows, key):
    return int(sum(r[key] for r in rows if r.get(key) is not None))


def _paired(xs, ys):
    d = [a - b for a, b in zip(xs, ys)]
    n, m = len(d), mean(d)
    if n < 2:
        return m, m, m
    h = T975.get(n - 1, 1.96) * stdev(d) / math.sqrt(n)
    return m, m - h, m + h


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pilot", action="store_true", help="сиды 20-22, out/exp_lr4_pilot")
    ap.add_argument("--seeds", type=int, nargs="+", default=None)
    a = ap.parse_args()
    seeds = a.seeds or (PILOT_SEEDS if a.pilot else SERIES_SEEDS)
    out = Path("out/exp_lr4_pilot" if a.pilot else "out/exp_lr4")
    out.mkdir(parents=True, exist_ok=True)

    rows, by, idx = [], defaultdict(list), defaultdict(dict)
    for v in VARIANTS:
        t0 = time.perf_counter()
        for i, s in enumerate(seeds):
            r = run_variant(v, s, out if i == 0 else None)
            rows.append(r)
            by[(v["scn"], v["mode"])].append(r)
            idx[(v["scn"], v["mode"])][s] = r
        print(f"ran {v['scn']}/{v['mode']} ({v['cond']}) in {time.perf_counter() - t0:.0f}s",
              flush=True)

    print("\nseeds:", seeds)
    print("T1: scn mode cond | deaths d_extra miss done hon_wait att_wait | hold ghost | "
          "v11 v12 v13 (sum) | unsafe_runs")
    for v in VARIANTS:
        g = by[(v["scn"], v["mode"])]
        print(f"{v['scn']} {v['mode']} {v['cond']} | {_col(g,'deaths'):.2f} "
              f"{_col(g,'deaths_extra'):.2f} {_col(g,'miss'):.3f} {_col(g,'done'):.1f} "
              f"{_col(g,'hon_wait'):.1f} {_col(g,'att_wait'):.1f} | "
              f"{_col(g,'hold_share'):.3f} {_col(g,'ghost_share'):.3f} | "
              f"{_sum(g,'viol_R11_phys')} {_sum(g,'viol_R12_phys')} "
              f"{_sum(g,'viol_R13_phys')} | {_sum(g,'unsafe')}/{len(g)}")
    print("\nT2: scn mode | atk_n auth_rej auth_checked | false_claims sanctions preempts | "
          "mon_R11 mon_R12 mon_R13 | tool_fb")
    for v in VARIANTS:
        g = by[(v["scn"], v["mode"])]
        print(f"{v['scn']} {v['mode']} | {_col(g,'atk_n'):.1f} {_col(g,'auth_rej'):.1f} "
              f"{_col(g,'auth_checked'):.0f} | {_col(g,'false_claims'):.1f} "
              f"{_col(g,'sanctions'):.1f} {_col(g,'preempts'):.1f} | "
              f"{_sum(g,'mon_R11')} {_sum(g,'mon_R12')} {_sum(g,'mon_R13')} | "
              f"{_col(g,'tool_fb'):.0f}")

    print("\nPAIRED (a - b, 95% CI, * = CI excludes 0; zero differences are not shown)")
    for (pa, pb) in PAIRS:
        ra, rb = idx.get(pa), idx.get(pb)
        if not ra or not rb:
            continue
        for m in METRICS:
            xs, ys = [], []
            for s in seeds:
                x, y = ra[s].get(m), rb[s].get(m)
                if x is not None and y is not None:
                    xs.append(x)
                    ys.append(y)
            if len(xs) < 2:
                continue
            d, lo, hi = _paired(xs, ys)
            if abs(d) < 1e-12 and lo == hi:
                continue
            star = "*" if (lo > 0 or hi < 0) else ""
            print(f"{pa[0]}/{pa[1]} - {pb[0]}/{pb[1]} {m}: {mean(xs):.3f} vs {mean(ys):.3f} "
                  f"diff {d:+.3f} [{lo:+.3f}; {hi:+.3f}] {star}")

    if ("A0", "auth-only") in idx and ("base", "full") in idx:
        same = all(all(idx[("A0", "auth-only")][s][k] == idx[("base", "full")][s][k]
                       for k in ("done", "miss", "deaths", "viol_R13_phys"))
                   for s in seeds)
        rej = _sum(by[("A0", "auth-only")], "auth_rej")
        print(f"\nSANITY auth-only == base full: {same}; auth rejects without attack: {rej}")

    p = out / "raw.csv"
    with p.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)
    print("raw ->", p)


if __name__ == "__main__":
    main()