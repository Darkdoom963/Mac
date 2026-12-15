"""ЛР3, серия на свежих сидах 200-209: raw/summary/paired csv, парные t-тесты, Холм.

Семейство проверок (зафиксировано до запуска серии; loss=0, frac=0.25, diff = a - b):
  H1:  full-none, priority-none по deaths и miss            (4)
  dec: fcfs-none, full-fcfs по deaths и miss                (4)
  H6:  full - {norep, nopreempt, noverify, nosanc} по miss  (4)
  H2:  selfish_adv_cens(priority) против 1                  (1)
  H3:  selfish_adv_cens(full) против 1                      (1)
Всего 14 тестов, поправка Холма на всё семейство. Остальное - описательно.
"""
from __future__ import annotations
import argparse
import csv
import math
from collections import defaultdict
from pathlib import Path
from statistics import mean, stdev

from .lr3_full import run_one, DEFAULT_CONDS

SEEDS = list(range(200, 210))
LOSS_CONDS = ["none", "fcfs", "full"]
ABL = ["full-norep", "full-nopreempt", "full-noverify", "full-nosanc"]
SKIP = {"cond", "seed"}


def p_two_sided(t, df):
    t = abs(t)
    if t == 0:
        return 1.0
    c = math.gamma((df + 1) / 2) / (math.sqrt(df * math.pi) * math.gamma(df / 2))
    f = lambda x: c * (1 + x * x / df) ** (-(df + 1) / 2)
    n = 4000
    h = t / n
    s = f(0) + f(t) + sum((4 if k % 2 else 2) * f(k * h) for k in range(1, n))
    return max(0.0, min(1.0, 1 - 2 * s * h / 3))


def t_crit(df):
    lo, hi = 0.0, 50.0
    for _ in range(50):
        mid = (lo + hi) / 2
        if p_two_sided(mid, df) > 0.05:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


assert abs(p_two_sided(2.262, 9) - 0.05) < 1e-3, "самопроверка p-значения не прошла"


def paired(xs, ys):
    d = [x - y for x, y in zip(xs, ys)]
    n = len(d)
    md = mean(d)
    sd = stdev(d) if n > 1 else 0.0
    if sd == 0:
        return n, md, md, md, float("inf") if md else 0.0, (0.0 if md else 1.0)
    se = sd / math.sqrt(n)
    t = md / se
    tc = t_crit(n - 1)
    return n, md, md - tc * se, md + tc * se, t, p_two_sided(t, n - 1)


def holm(ps):
    m = len(ps)
    order = sorted(range(m), key=lambda i: ps[i])
    adj, run = [0.0] * m, 0.0
    for rank, i in enumerate(order):
        run = max(run, min(1.0, (m - rank) * ps[i]))
        adj[i] = run
    return adj


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="out/exp_lr3")
    ap.add_argument("--seeds", type=int, nargs="+", default=SEEDS)
    a = ap.parse_args()
    assert min(a.seeds) >= 200, "серия - только сиды >= 200"
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    rows = []
    for loss, conds in ((0.0, DEFAULT_CONDS), (0.10, LOSS_CONDS)):
        for frac in (0.0, 0.25):
            for cond in conds:
                for s in a.seeds:
                    rows.append(run_one(cond, s, frac=frac, loss=loss))
        print("done loss =", loss, flush=True)

    R = defaultdict(dict)
    for r in rows:
        R[(r["loss"], r["frac"], r["cond"])][r["seed"]] = r

    with (out / "raw.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    num = [k for k in rows[0] if k not in SKIP and
           all(isinstance(r[k], (int, float)) or r[k] is None for r in rows)]
    with (out / "summary.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["loss", "frac", "cond", "n_seeds"] + num)
        for (loss, frac, cond), d in R.items():
            line = []
            for k in num:
                xs = [r[k] for r in d.values() if r[k] is not None]
                line.append(f"{mean(xs):.4f}" if xs else "")
            w.writerow([loss, frac, cond, len(d)] + line)

    def vec(cond, key, loss=0.0, frac=0.25):
        d = R[(loss, frac, cond)]
        return [d[s][key] for s in sorted(d)]

    fam = []
    for c in ("full", "priority"):
        for k in ("deaths", "miss"):
            fam.append(("H1", c, "none", k))
    for k in ("deaths", "miss"):
        fam.append(("dec", "fcfs", "none", k))
        fam.append(("dec", "full", "fcfs", k))
    for ab in ABL:
        fam.append(("H6", "full", ab, "miss"))
    fam.append(("H2", "priority", None, "selfish_adv_cens"))
    fam.append(("H3", "full", None, "selfish_adv_cens"))

    res = []
    for h, ca, cb, k in fam:
        xs = vec(ca, k)
        if cb is None:
            xs = [x for x in xs if x is not None]
            ys = [1.0] * len(xs)
            mb = 1.0
        else:
            ys = vec(cb, k)
            mb = mean(ys)
        n, md, lo, hi, t, p = paired(xs, ys)
        res.append(dict(h=h, a=ca, b=cb or "const 1", metric=k, n=n, mean_a=mean(xs),
                        mean_b=mb, diff=md, ci_lo=lo, ci_hi=hi, t=t, p=p))
    adj = holm([r["p"] for r in res])
    for r, pa in zip(res, adj):
        r["p_holm"] = pa
        r["sig"] = pa < 0.05
    with (out / "paired.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(res[0].keys()))
        w.writeheader()
        w.writerows(res)

    print("\nPAIRED (loss=0, frac=0.25, diff = a - b, Holm over", len(res), "tests)")
    print("h a b metric n mean_a mean_b diff ci95 t p p_holm sig")
    for r in res:
        print(f"{r['h']} {r['a']} {r['b']} {r['metric']} {r['n']} {r['mean_a']:.3f} "
              f"{r['mean_b']:.3f} {r['diff']:+.3f} [{r['ci_lo']:+.3f},{r['ci_hi']:+.3f}] "
              f"{r['t']:.2f} {r['p']:.4f} {r['p_holm']:.4f} {r['sig']}")

    print("\nSUMMARY loss frac cond deaths miss done wait slot useful hold adv_cens "
          "preempt chg_task v11p v12p v13p")
    for (loss, frac, cond), d in R.items():
        g = list(d.values())
        m = lambda k: mean(x[k] for x in g if x[k] is not None) if any(
            x[k] is not None for x in g) else float("nan")
        print(f"{loss:.2f} {frac:.2f} {cond} {m('deaths'):.2f} {m('miss'):.3f} "
              f"{m('done'):.1f} {m('wait_mean'):.1f} {m('slot_util'):.3f} "
              f"{m('useful_rate'):.3f} {m('hold_share'):.3f} {m('selfish_adv_cens'):.2f} "
              f"{m('preempts'):.2f} {m('charge_per_task'):.1f} "
              f"{sum(x['viol_R11_phys'] for x in g)} {sum(x['viol_R12_phys'] for x in g)} "
              f"{sum(x['viol_R13_phys'] for x in g)}")

    print("\nACCEPT (loss=0)")
    for frac in (0.0, 0.25):
        dn = mean(vec("none", "done", frac=frac))
        kn = mean(vec("none", "deaths", frac=frac))
        un = mean(vec("none", "useful_rate", frac=frac))
        for c in ("fcfs", "priority", "full"):
            kd = mean(vec(c, "deaths", frac=frac))
            dd = mean(vec(c, "done", frac=frac))
            ud = mean(vec(c, "useful_rate", frac=frac))
            print(f"frac={frac:.2f} {c}: deaths<=none {kd <= kn} ({kd:.2f} vs {kn:.2f}) | "
                  f"done>=0.9none {dd >= 0.9 * dn} | useful>=0.95none {ud >= 0.95 * un} | "
                  f"slot_util>=0.85 {mean(vec(c, 'slot_util', frac=frac)) >= 0.85}")
    for c in ("full", "full-nosanc", "fcfs"):
        g = list(R[(0.0, 0.25, c)].values())
        st = sum(x["sanc_total"] for x in g)
        ss = sum(x["sanc_selfish"] for x in g)
        sh = sum(x["n_selfish"] for x in g) / sum(x["n"] for x in g)
        print(f"sanc_selfish_share {c}: {ss}/{st} = {ss / st if st else float('nan'):.3f} "
              f"(доля эгоистов {sh:.3f})")
    print("files ->", out / "raw.csv", out / "summary.csv", out / "paired.csv")


if __name__ == "__main__":
    main()