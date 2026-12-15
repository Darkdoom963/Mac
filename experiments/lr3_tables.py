"""Компактные таблицы по серии микромира: python -m mas.experiments.lr3_tables"""
import csv
from pathlib import Path

SRC = Path("out") / "exp_lr3_micro"
POL = ["none", "fcfs", "priority", "full-norep", "full-nopreempt",
       "full-noverify", "full-nosanc", "full"]
CELLS = [(n, lam) for n in (10, 12) for lam in (0.10, 0.12, 0.15)]


def f(x, k=3):
    return "-" if x in ("", None) else f"{float(x):.{k}f}"


def table(S, metric, loss, title):
    print(f"\n== {title} (p_loss={loss}) ==")
    print(f"{'policy':16s}" + "".join(f"{n}/{lam:<6}" for n, lam in CELLS))
    for p in POL:
        line = f"{p:16s}"
        for n, lam in CELLS:
            r = S.get((p, n, lam, loss))
            line += f"{f(r[metric + '_mean']) if r else '-':9s}"
        print(line)


def main():
    S = {}
    for r in csv.DictReader(open(SRC / "summary.csv", encoding="utf-8")):
        S[(r["policy"], int(r["N"]), float(r["lam"]), float(r["p_loss"]))] = r
    P = list(csv.DictReader(open(SRC / "paired.csv", encoding="utf-8")))

    for m, t in (("deaths", "deaths"), ("miss_rate", "miss_rate"),
                 ("useful_rate", "useful_rate"), ("selfish_adv_cens", "selfish_adv_cens"),
                 ("hold_share", "hold_share"), ("sanc_selfish_share", "sanc_selfish_share")):
        table(S, m, 0.0, t)

    print("\n== H5: full, effect of loss ==")
    for m in ("deaths", "miss_rate", "useful_rate", "msgs_per_task"):
        for loss in (0.0, 0.05, 0.10):
            print(f"{m:14s} loss={loss:<5}" + "".join(
                f"{f(S[('full', n, lam, loss)][m + '_mean']):9s}" for n, lam in CELLS))

    print("\n== selfish_adv_cens vs 1 (p_loss=0): mean, #>1, #<1, p_perm ==")
    for p in POL:
        line = f"{p:16s}"
        for n, lam in CELLS:
            for d in P:
                if (d["b"] == "const 1" and d["a"] == p and d["metric"] == "selfish_adv_cens"
                        and int(d["N"]) == n and float(d["lam"]) == lam and float(d["p_loss"]) == 0.0):
                    line += f"{f(d['mean_a'], 2)}({d['a_gt_b']}/{d['a_lt_b']},p={f(d['p_perm'], 2)}) "
        print(line)

    print("\n== full vs ablations, p_loss=0: mean_diff (p_perm) ==")
    for b in ("fcfs", "priority", "full-norep", "full-nopreempt", "full-noverify", "full-nosanc"):
        for m in ("deaths", "miss_rate"):
            line = f"{b:15s}{m:10s}"
            for n, lam in CELLS:
                for d in P:
                    if (d["a"] == "full" and d["b"] == b and d["metric"] == m and int(d["N"]) == n
                            and float(d["lam"]) == lam and float(d["p_loss"]) == 0.0):
                        line += f"{f(d['mean_diff']):>8s}({f(d['p_perm'], 2)}) "
            print(line)


if __name__ == "__main__":
    main()