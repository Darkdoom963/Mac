"""Графики ЛР2 по out/exp/summary.csv -> docs/generated/exp_*.png"""
from __future__ import annotations

import argparse
import csv
import math
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

COLORS = {"centralized": "tab:blue", "contract_net": "tab:red", "auction": "tab:green"}
NAN = float("nan")


def load(path):
    rows = []
    with open(path, encoding="utf-8", newline="") as fh:
        for r in csv.DictReader(fh):
            rows.append({k: (v if k == "mechanism" else (float(v) if v != "" else NAN))
                         for k, v in r.items()})
    return rows


def pick(rows, mech, **fixed):
    return [r for r in rows if r["mechanism"] == mech
            and all(abs(r[k] - v) < 1e-9 for k, v in fixed.items())]


def lines(ax, rows, mechs, xkey, xlabel, metric, ylabel, fixed):
    drawn = False
    for mech in mechs:
        pts = sorted(pick(rows, mech, **fixed), key=lambda r: r[xkey])
        if not pts:
            continue
        ax.errorbar([p[xkey] for p in pts], [p[metric + "_mean"] for p in pts],
                    yerr=[0.0 if math.isnan(p[metric + "_ci"]) else p[metric + "_ci"] for p in pts],
                    marker="o", capsize=3, label=mech, color=COLORS.get(mech))
        drawn = True
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.grid(alpha=0.3)
    if drawn:
        ax.legend()
    else:
        ax.text(0.5, 0.5, "нет данных для этого среза", ha="center", transform=ax.transAxes)


def two_panel(rows, mechs, path, title, xkey, xlabel, fixed, panels):
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.2))
    for ax, (metric, ylabel) in zip(axes, panels):
        lines(ax, rows, mechs, xkey, xlabel, metric, ylabel, fixed)
    fig.suptitle(title)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)
    print("Сохранено:", path)


def pareto(rows, mechs, baseline, loss, path):
    fig, ax = plt.subplots(figsize=(6.5, 5))
    cells = sorted({(r["n_robots"], r["arrival_rate"]) for r in rows
                    if abs(r["loss_prob"] - loss) < 1e-9})
    for mech in mechs:
        if mech == baseline:
            continue
        xs, ys, labels = [], [], []
        for nr, ar in cells:
            a = pick(rows, mech, n_robots=nr, arrival_rate=ar, loss_prob=loss)
            b = pick(rows, baseline, n_robots=nr, arrival_rate=ar, loss_prob=loss)
            if not a or not b:
                continue
            ma, mb = a[0]["messages_per_done_task_mean"], b[0]["messages_per_done_task_mean"]
            fa, fb = a[0]["mean_flow_time_mean"], b[0]["mean_flow_time_mean"]
            if any(math.isnan(v) for v in (ma, mb, fa, fb)) or mb == 0 or fb == 0:
                continue
            xs.append(ma / mb)
            ys.append(fa / fb)
            labels.append(f"{int(nr)}р, λ={ar}")
        ax.scatter(xs, ys, label=mech, color=COLORS.get(mech), s=40)
        for x, y, t in zip(xs, ys, labels):
            ax.annotate(t, (x, y), fontsize=6, xytext=(3, 3), textcoords="offset points")
    ax.scatter([1], [1], marker="*", s=150, color=COLORS.get(baseline, "black"),
               label=f"{baseline} (эталон)")
    ax.axvline(1, ls="--", color="gray", lw=0.8)
    ax.axhline(1, ls="--", color="gray", lw=0.8)
    ax.set_xlabel("сообщений на задачу / эталон (правее = дороже)")
    ax.set_ylabel("среднее время выполнения / эталон (ниже = лучше)")
    ax.set_title(f"Стоимость координации и качество относительно {baseline}, потери {loss}")
    ax.grid(alpha=0.3)
    ax.legend()
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)
    print("Сохранено:", path)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--summary", default=os.path.join("out", "exp", "summary.csv"))
    p.add_argument("--out", default=os.path.join("docs", "generated"))
    p.add_argument("--robots-fixed", type=float, default=5)
    p.add_argument("--arrival-fixed", type=float, default=0.5)
    p.add_argument("--loss-fixed", type=float, default=0.0)
    p.add_argument("--baseline", default="centralized")
    a = p.parse_args()

    rows = load(a.summary)
    present = {r["mechanism"] for r in rows}
    mechs = sorted(present, key=lambda m: list(COLORS).index(m) if m in COLORS else 99)
    os.makedirs(a.out, exist_ok=True)
    R, A, L = a.robots_fixed, a.arrival_fixed, a.loss_fixed

    two_panel(rows, mechs, os.path.join(a.out, "exp_scaling.png"),
              f"Масштабирование по числу роботов (λ={A}, потери {L})",
              "n_robots", "число роботов", dict(arrival_rate=A, loss_prob=L),
              [("messages_per_done_task", "сообщений на выполненную задачу"),
               ("makespan", "makespan, тиков")])
    two_panel(rows, mechs, os.path.join(a.out, "exp_load.png"),
              f"Влияние нагрузки ({int(R)} роботов, потери {L})",
              "arrival_rate", "интенсивность заявок λ", dict(n_robots=R, loss_prob=L),
              [("mean_flow_time", "среднее время выполнения, тиков"),
               ("deadline_met_ratio", "доля заявок в срок")])
    two_panel(rows, mechs, os.path.join(a.out, "exp_loss.png"),
              f"Устойчивость к потерям сообщений ({int(R)} роботов, λ={A})",
              "loss_prob", "вероятность потери сообщения", dict(n_robots=R, arrival_rate=A),
              [("completion_ratio", "доля выполненных заявок"),
               ("mean_flow_time", "среднее время выполнения, тиков")])
    pareto(rows, mechs, a.baseline, L, os.path.join(a.out, "exp_pareto.png"))


if __name__ == "__main__":
    main()