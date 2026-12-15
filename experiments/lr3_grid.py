"""ЛР3: серия на микромире (отладочная; финальные выводы делаются на полной МАС).

Запуск:
  python -m mas.experiments.lr3_grid --smoke         # проверка скрипта: 2 сида, одна ячейка
  python -m mas.experiments.lr3_grid --jobs 4        # полная серия, сиды 100-109
  python -m mas.experiments.lr3_grid --reuse         # пересчитать статистику из raw.csv
"""
from __future__ import annotations

import argparse
import csv
import math
import statistics as st
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from mas.experiments.lr3_microworld import run

# --- замороженная сетка (не менять после просмотра результатов) ---------------
POLICIES = ["none", "fcfs", "priority", "full-norep", "full-nopreempt",
            "full-noverify", "full-nosanc", "full"]
FLEET = [10, 12]
LAMS = [0.10, 0.12, 0.15]
LOSS = [0.0, 0.05, 0.10]
SEEDS = list(range(100, 110))            # свежие; сиды 0-9 были калибровочными

BASELINES = ("none", "fcfs", "priority")
ABLATIONS = ("full-norep", "full-nopreempt", "full-noverify", "full-nosanc")

KEYS = ("deaths", "dead_frac", "miss_rate", "done",
        "slot_util", "useful_rate", "hold_share",
        "starve_share", "starve_booked_share",
        "wait_mean", "wait_mean_cens", "wait_p95", "wait_max",
        "jain_tasks", "selfish_adv", "selfish_adv_cens",
        "msgs_per_task", "preempts", "sanctions", "sanc_selfish_share")
VIOL = ("viol_R11", "viol_R12", "viol_R13", "viol_R14")
EXTRA = ("n_selfish", "false_claims")
PRIMARY = ("deaths", "miss_rate")        # главные тесты full против none
T_CRIT = {9: 2.262}                      # t_0.975; df = n-1 (R9, десять сидов)
RESERVED = {"policy", "N", "n", "lam", "p", "seed", "loss"}
OUT = Path("out") / "exp_lr3_micro"


# ------------------------------------------------------------------ вспомогательное
def val(r, k):
    v = r.get(k)
    if v is None:
        return None
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(v) else v


def agg(xs):
    xs = [x for x in xs if x is not None]
    if not xs:
        return None, None, None, None
    sd = st.stdev(xs) if len(xs) > 1 else 0.0
    ci = T_CRIT.get(len(xs) - 1, float("nan")) * sd / math.sqrt(len(xs)) if len(xs) > 1 else 0.0
    return st.mean(xs), sd, ci, st.median(xs)


def sign_flip_p(d):
    """Точный двусторонний перестановочный тест знаков для суммы d (2^n вариантов)."""
    if not d:
        return None
    sums = [0.0]
    for x in d:
        sums = [s + x for s in sums] + [s - x for s in sums]
    obs = abs(sum(d))
    cnt = sum(1 for s in sums if abs(s) >= obs - 1e-12)
    return cnt / len(sums)


def paired_t(d):
    if len(d) < 2:
        return None
    sd = st.stdev(d)
    return st.mean(d) / (sd / math.sqrt(len(d))) if sd > 0 else 0.0


def rnd(x, k=6):
    return None if x is None or (isinstance(x, float) and math.isnan(x)) else round(x, k)


# ------------------------------------------------------------------ прогон
def _job(a):
    pol, n, lam, loss, seed = a
    return a, run(pol, n, lam, loss, seed)


def pack(a, r):
    pol, n, lam, loss, seed = a
    row = {"policy": pol, "n": n, "lam": lam, "loss": loss, "seed": seed}
    for k, v in r.items():
        if k in RESERVED:
            continue
        if isinstance(v, bool):
            v = int(v)
        if v is None or isinstance(v, (int, float)):
            row[k] = v
    return row


def simulate(jobs, n_jobs):
    rows, t0 = [], time.time()

    def tick(i):
        if i % 50 == 0 or i == len(jobs):
            print(f"  {i}/{len(jobs)}  {time.time() - t0:.0f} с", flush=True)

    if n_jobs > 1:
        with ProcessPoolExecutor(max_workers=n_jobs) as ex:
            for i, (a, r) in enumerate(ex.map(_job, jobs, chunksize=4), 1):
                rows.append(pack(a, r))
                tick(i)
    else:
        for i, a in enumerate(jobs, 1):
            rows.append(pack(*_job(a)))
            tick(i)
    return rows


def write_raw(rows, path):
    cols = []
    for r in rows:
        for k in r:
            if k not in cols:
                cols.append(k)
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)


def read_raw(path):
    rows = []
    with open(path, encoding="utf-8", newline="") as f:
        for d in csv.DictReader(f):
            row = {}
            for k, v in d.items():
                if k == "policy":
                    row[k] = v
                elif v in ("", None):
                    row[k] = None
                else:
                    try:
                        row[k] = float(v)
                    except ValueError:
                        row[k] = None
            row["n"] = int(row["n"])
            row["seed"] = int(row["seed"])
            rows.append(row)
    return rows


# ------------------------------------------------------------------ анализ
def analyse(rows, out):
    G = {}
    for r in rows:
        G.setdefault((r["policy"], r["n"], r["lam"], r["loss"]), {})[r["seed"]] = r
    cells = sorted({(n, lam, loss) for (_, n, lam, loss) in G})
    present = {k for r in rows for k, v in r.items() if v is not None}
    absent = [k for k in KEYS + VIOL if k not in present]
    if absent:
        print("ВНИМАНИЕ: этих метрик нет в результатах run() (колонки пустые):", absent)

    # ---- summary.csv
    allk = KEYS + VIOL + EXTRA
    cols = ["policy", "N", "lam", "p_loss", "n_seeds"]
    for k in allk:
        cols += [f"{k}_mean", f"{k}_sd", f"{k}_ci95", f"{k}_med"]
    with open(out / "summary.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(cols)
        for (pol, n, lam, loss), by_seed in sorted(G.items()):
            line = [pol, n, lam, loss, len(by_seed)]
            for k in allk:
                m, s, ci, md = agg([val(r, k) for r in by_seed.values()])
                line += [rnd(m), rnd(s), rnd(ci), rnd(md)]
            w.writerow(line)

    # ---- paired.csv
    n_primary = len(cells) * len(BASELINES + ABLATIONS) * len(PRIMARY)
    pcols = ["N", "lam", "p_loss", "metric", "a", "b", "n_pairs", "mean_a", "mean_b",
             "mean_diff", "median_diff", "a_lt_b", "a_gt_b", "ties",
             "t", "t_signif_0.05", "p_perm", "primary"]
    with open(out / "paired.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(pcols)

        def emit(n, lam, loss, k, a, b, xs, ys):
            d = [x - y for x, y in zip(xs, ys)]
            t = paired_t(d)
            crit = T_CRIT.get(len(d) - 1)
            sig = (abs(t) > crit) if (t is not None and crit) else ""
            prim = int(a == "full" and b in BASELINES and k in PRIMARY)
            w.writerow([n, lam, loss, k, a, b, len(d),
                        rnd(st.mean(xs)), rnd(st.mean(ys)), rnd(st.mean(d)),
                        rnd(st.median(d)),
                        sum(1 for z in d if z < -1e-12),
                        sum(1 for z in d if z > 1e-12),
                        sum(1 for z in d if abs(z) <= 1e-12),
                        rnd(t, 3), sig, rnd(sign_flip_p(d)), prim])

        for (n, lam, loss) in cells:
            A = G.get(("full", n, lam, loss), {})
            for b in BASELINES + ABLATIONS:
                B = G.get((b, n, lam, loss), {})
                for k in KEYS:
                    xs, ys = [], []
                    for s in sorted(set(A) & set(B)):
                        x, y = val(A[s], k), val(B[s], k)
                        if x is not None and y is not None:
                            xs.append(x)
                            ys.append(y)
                    if xs:
                        emit(n, lam, loss, k, "full", b, xs, ys)
            # выгода эгоистов против 1 (H2, H3): только цензурированная метрика
            for pol in POLICIES:
                xs = [val(r, "selfish_adv_cens") for r in G.get((pol, n, lam, loss), {}).values()]
                xs = [x for x in xs if x is not None]
                if xs:
                    emit(n, lam, loss, "selfish_adv_cens", pol, "const 1", xs, [1.0] * len(xs))

    # ---- консоль
    print("\nНарушения R11-R14 (сумма по всем прогонам; считаются такты, не события):")
    for pol in POLICIES:
        tot = {v: sum((val(r, v) or 0) for r in rows if r["policy"] == pol) for v in VIOL}
        print(f"  {pol:16s}", {k: int(x) for k, x in tot.items()})

    thr = 0.05 / n_primary if n_primary else 0.05
    print(f"\nfull против none, p_loss=0 (порог Бонферрони для главных тестов: {thr:.4f}):")
    with open(out / "paired.csv", encoding="utf-8") as f:
        for d in csv.DictReader(f):
            if d["b"] == "none" and float(d["p_loss"]) == 0.0 and \
                    d["metric"] in ("deaths", "dead_frac", "miss_rate", "useful_rate"):
                print(f"  N={d['N']} lam={d['lam']} {d['metric']:11s} "
                      f"{float(d['mean_a']):.3f} vs {float(d['mean_b']):.3f}  "
                      f"diff={float(d['mean_diff']):+.3f}  "
                      f"(<{d['a_lt_b']} >{d['a_gt_b']} ={d['ties']})  p={d['p_perm']}")
    print(f"\nФайлы: {out.resolve()}")


# ------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--smoke", action="store_true")
    ap.add_argument("--reuse", action="store_true")
    ap.add_argument("--jobs", type=int, default=1)
    args = ap.parse_args()

    seeds, fleet, lams, loss = SEEDS, FLEET, LAMS, LOSS
    out = OUT
    if args.smoke:
        seeds, fleet, lams, loss = SEEDS[:2], [12], [0.12], [0.0]
        out = OUT / "smoke"
    assert min(seeds) >= 100, "серия должна идти на свежих сидах"
    out.mkdir(parents=True, exist_ok=True)
    raw = out / "raw.csv"

    if args.reuse:
        rows = read_raw(raw)
    else:
        jobs = [(p, n, lam, ls, s) for n in fleet for lam in lams for ls in loss
                for p in POLICIES for s in seeds]
        print(f"Прогонов: {len(jobs)}")
        rows = simulate(jobs, args.jobs)
        write_raw(rows, raw)
    analyse(rows, out)


if __name__ == "__main__":
    main()