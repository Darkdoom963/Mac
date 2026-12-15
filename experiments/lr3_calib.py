import statistics as st
from mas.experiments.lr3_microworld import run

KEYS = ["deaths", "miss_rate", "done", "slot_util", "useful_rate",
        "selfish_adv_cens", "preempts", "sanctions"]
ALL = ("none", "fcfs", "priority", "full")
ABL = ("full-norep", "full-nopreempt", "full-noverify", "full-nosanc")


def block(n, lam, p, pols, seeds=range(10)):
    for pol in pols:
        rs = [run(pol, n, lam, p, s) for s in seeds]
        m = {k: round(st.mean(r[k] for r in rs), 3) for k in KEYS}
        viol = sum(r[f"viol_R{i}"] for r in rs for i in (11, 12, 13, 14))
        sd = round(st.stdev(r["miss_rate"] for r in rs), 3)
        print(f"N={n} lam={lam} p={p} {pol:15s}", m, "sd_miss", sd, "VIOL", viol, flush=True)


if __name__ == "__main__":
    for n in (10, 12):
        for lam in (0.10, 0.12, 0.15):
            block(n, lam, 0.0, ALL + ABL)
    block(12, 0.12, 0.10, ALL)      # проверка при потерях 10%