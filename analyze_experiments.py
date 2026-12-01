"""Анализ out/exp/raw.csv:
1) потери: доля выполненных заявок и число тиков до остановки;
2) чувствительность рейтинга по стоимости координации к весам alpha/beta/gamma."""
from __future__ import annotations

import argparse
import csv
import itertools
import os
from collections import defaultdict


def load(path):
    rows = []
    with open(path, encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            rows.append({k: (v if k == "mechanism" else (float(v) if v != "" else None))
                         for k, v in r.items()})
    return rows


def mean(xs):
    xs = list(xs)
    return sum(xs) / len(xs) if xs else float("nan")


def cost(r, al, be, ga):
    n = max(r["tasks_done"] or 0, 1)
    lat = r["assign_latency_mean"] or 0.0
    return al * r["alloc_messages"] / n + be * lat + ga * r["defers"] / n


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--raw", default=os.path.join("out", "exp", "raw.csv"))
    p.add_argument("--arrival", type=float, default=0.5)
    p.add_argument("--loss", type=float, default=0.0, help="потери для части 2")
    a = p.parse_args()

    rows = [r for r in load(a.raw) if abs(r["arrival_rate"] - a.arrival) < 1e-9]
    mechs = sorted({r["mechanism"] for r in rows})

    print(f"=== 1. Потери (arrival_rate={a.arrival}) ===")
    print(f"{'loss':>5s} {'robots':>7s} {'mechanism':14s} {'completion':>10s} {'ticks':>8s}")
    g = defaultdict(list)
    for r in rows:
        g[(r["loss_prob"], r["n_robots"], r["mechanism"])].append(r)
    for (lo, nr, m), rs in sorted(g.items()):
        print(f"{lo:5.2f} {int(nr):7d} {m:14s} "
              f"{mean(x['completion_ratio'] for x in rs):10.3f} "
              f"{mean(x['ticks'] for x in rs):8.1f}")

    print(f"\n=== 2. Чувствительность рейтинга к весам (потери {a.loss}) ===")
    print("27 наборов весов: alpha∈{0.5,1,2}, beta∈{0.5,1,2}, gamma∈{0,3,6}.")
    print("Для каждого числа роботов: в скольких наборах механизм дешевле всех.")
    weights = list(itertools.product([0.5, 1, 2], [0.5, 1, 2], [0, 3, 6]))
    cells = sorted({r["n_robots"] for r in rows if abs(r["loss_prob"] - a.loss) < 1e-9})
    for nr in cells:
        wins = {m: 0 for m in mechs}
        for al, be, ga in weights:
            avg = {m: mean(cost(r, al, be, ga) for r in rows
                           if r["mechanism"] == m and r["n_robots"] == nr
                           and abs(r["loss_prob"] - a.loss) < 1e-9)
                   for m in mechs}
            wins[min(avg, key=avg.get)] += 1
        print(f"роботов {int(nr):2d}: " + ", ".join(f"{m} {w}/27" for m, w in wins.items()))


if __name__ == "__main__":
    main()