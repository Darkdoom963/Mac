"""Серии экспериментов ЛР2: сетка параметров x механизмы x seed -> CSV."""
from __future__ import annotations

import argparse
import csv
import dataclasses
import itertools
import math
import os
import statistics
import time
from collections import defaultdict
from typing import Any, Dict, List, Optional, Sequence

from mas.config import ScenarioConfig
from mas.mechanisms.allocation import ALLOCATION_MECHANISMS
from mas.sim.simulation import Simulation

METRICS = [
    "tasks_done", "completion_ratio", "makespan", "mean_flow_time",
    "p95_flow_time", "deadline_met_ratio", "messages_sent",
    "messages_per_done_task", "messages_dropped", "alloc_messages",
    "assign_latency_mean", "defers", "declines", "resends", "coordination_cost",
    "mean_utilization", "fairness_jain_tasks", "robots_broken",
    "duplicate_completions", "ticks", "intake_messages", "order_resends", "order_gave_up",
]
# метрики, для которых считаем парные разности относительно базового механизма
PAIRED = ["completion_ratio", "makespan", "mean_flow_time",
          "deadline_met_ratio", "messages_per_done_task", "coordination_cost"]
FACTORS = ["n_robots", "arrival_rate", "loss_prob"]

# t-критические значения, двусторонний 95 %; для промежуточных df берём
# ближайшее меньшее (интервал чуть шире, т.е. консервативнее)
_T95 = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447,
        7: 2.365, 8: 2.306, 9: 2.262, 10: 2.228, 15: 2.131, 20: 2.086,
        25: 2.060, 30: 2.042}


def t_crit(df: int) -> float:
    if df < 1:
        return float("nan")
    if df > 30:
        return 1.96
    return _T95[max(k for k in _T95 if k <= df)]


def mean_ci(xs: Sequence[Optional[float]]):
    """(среднее, полуширина 95 % ДИ, n). None во входных данных пропускаются."""
    v = [float(x) for x in xs if x is not None]
    n = len(v)
    if n == 0:
        return None, None, 0
    m = sum(v) / n
    if n < 2:
        return m, None, n
    return m, t_crit(n - 1) * statistics.stdev(v) / math.sqrt(n), n


def run_grid(base: ScenarioConfig, mechs, robots, arrivals, losses, seeds: int,
             verbose: bool = True) -> List[Dict[str, Any]]:
    combos = list(itertools.product(mechs, robots, arrivals, losses, range(seeds)))
    rows: List[Dict[str, Any]] = []
    t0 = time.time()
    for i, (mech, nr, ar, lo, s) in enumerate(combos, 1):
        cfg = dataclasses.replace(base, allocation=mech, n_robots=nr,
                                  arrival_rate=ar, loss_prob=lo,
                                  seed=base.seed + s)
        m = Simulation(cfg, []).run()
        row: Dict[str, Any] = {"mechanism": mech, "n_robots": nr,
                               "arrival_rate": ar, "loss_prob": lo,
                               "seed": cfg.seed}
        for k in METRICS:
            row[k] = m.get(k)
        rows.append(row)
        if verbose and (i % 50 == 0 or i == len(combos)):
            el = time.time() - t0
            eta = el / i * (len(combos) - i)
            print(f"  {i}/{len(combos)} прогонов, прошло {el:.0f} с, осталось ~{eta:.0f} с")
    return rows


def summarize(raw: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    groups: Dict[tuple, list] = defaultdict(list)
    for r in raw:
        groups[(r["mechanism"],) + tuple(r[f] for f in FACTORS)].append(r)
    out = []
    for key, rs in sorted(groups.items()):
        row: Dict[str, Any] = {"mechanism": key[0], **dict(zip(FACTORS, key[1:])),
                               "n_runs": len(rs)}
        for k in METRICS:
            m, h, _ = mean_ci([r[k] for r in rs])
            row[k + "_mean"], row[k + "_ci"] = m, h
        out.append(row)
    return out


def paired(raw: List[Dict[str, Any]], baseline: str) -> List[Dict[str, Any]]:
    """Парные разности (механизм - baseline) по одинаковым seed в каждой ячейке.
    Один seed = одинаковый поток заявок и одинаковые роботы, поэтому пары корректны."""
    idx: Dict[tuple, Dict[str, dict]] = defaultdict(dict)
    for r in raw:
        idx[tuple(r[f] for f in FACTORS) + (r["seed"],)][r["mechanism"]] = r
    cells = sorted({k[:-1] for k in idx})
    mechs = sorted({r["mechanism"] for r in raw} - {baseline})
    out = []
    for cell in cells:
        members = [d for k, d in idx.items() if k[:-1] == cell]
        for mech in mechs:
            for k in PAIRED:
                diffs = [d[mech][k] - d[baseline][k] for d in members
                         if mech in d and baseline in d
                         and d[mech][k] is not None and d[baseline][k] is not None]
                m, h, n = mean_ci(diffs)
                sig = "" if (m is None or h is None) else ("yes" if abs(m) > h else "no")
                out.append({"baseline": baseline, "mechanism": mech,
                            **dict(zip(FACTORS, cell)), "metric": k,
                            "mean_diff": m, "ci95": h, "n_pairs": n,
                            "significant": sig})
    return out


def write_csv(path: str, rows: List[Dict[str, Any]]) -> None:
    if not rows:
        return
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        for r in rows:
            w.writerow({k: ("" if v is None else (round(v, 6) if isinstance(v, float) else v))
                        for k, v in r.items()})


def _cell(r: Dict[str, Any], k: str) -> str:
    m, h = r[k + "_mean"], r[k + "_ci"]
    if m is None:
        return "—"
    return f"{m:.2f}±{h:.2f}" if h is not None else f"{m:.2f}"


def print_slice(summary, arrival: float, loss: float) -> None:
    rows = [r for r in summary if abs(r["arrival_rate"] - arrival) < 1e-9
            and abs(r["loss_prob"] - loss) < 1e-9]
    if not rows:
        return
    cols = ["messages_per_done_task", "makespan", "mean_flow_time",
            "deadline_met_ratio", "coordination_cost"]
    print(f"\n=== arrival_rate={arrival}, loss={loss}: среднее ± 95% ДИ ===")
    for nr in sorted({r["n_robots"] for r in rows}):
        print(f"\nроботов: {nr}")
        print(f"{'mechanism':14s}" + "".join(f"{c:>26s}" for c in cols))
        for r in rows:
            if r["n_robots"] == nr:
                print(f"{r['mechanism']:14s}" + "".join(f"{_cell(r, c):>26s}" for c in cols))


def main() -> None:
    p = argparse.ArgumentParser(description="Серии экспериментов ЛР2")
    p.add_argument("--out", default=os.path.join("out", "exp"))
    p.add_argument("--seeds", type=int, default=10)
    p.add_argument("--seed", type=int, default=42, help="базовый seed")
    p.add_argument("--tasks", type=int, default=40)
    p.add_argument("--robots", type=int, nargs="+", default=[3, 5, 8, 12])
    p.add_argument("--arrivals", type=float, nargs="+", default=[0.25, 0.5, 1.0])
    p.add_argument("--losses", type=float, nargs="+", default=[0.0, 0.05, 0.1])
    p.add_argument("--mechanisms", nargs="+", default=list(ALLOCATION_MECHANISMS),
                   choices=list(ALLOCATION_MECHANISMS))
    p.add_argument("--baseline", default="centralized")
    p.add_argument("--show-arrival", type=float, default=0.5)
    p.add_argument("--quick", action="store_true", help="маленькая сетка для проверки")
    p.add_argument("--ack", action="store_true", help="включить сверку назначений")
    p.add_argument("--order-ack", action="store_true", help="заказчик повторяет task.new до подтверждения")
    a = p.parse_args()
    if a.quick:
        a.seeds, a.robots, a.arrivals, a.losses = 3, [3, 5], [0.5], [0.0, 0.1]
        a.show_arrival = 0.5

    base = ScenarioConfig(n_tasks=a.tasks, seed=a.seed, assign_ack=a.ack, order_ack=a.order_ack)
    total = len(a.mechanisms) * len(a.robots) * len(a.arrivals) * len(a.losses) * a.seeds
    print(f"Прогонов: {total}")
    raw = run_grid(base, a.mechanisms, a.robots, a.arrivals, a.losses, a.seeds)
    summary = summarize(raw)

    os.makedirs(a.out, exist_ok=True)
    write_csv(os.path.join(a.out, "raw.csv"), raw)
    write_csv(os.path.join(a.out, "summary.csv"), summary)
    if a.baseline in a.mechanisms and len(a.mechanisms) > 1:
        write_csv(os.path.join(a.out, "paired.csv"), paired(raw, a.baseline))
    print(f"Файлы записаны в {a.out}: raw.csv, summary.csv, paired.csv")

    for lo in a.losses:
        print_slice(summary, a.show_arrival, lo)


if __name__ == "__main__":
    main()