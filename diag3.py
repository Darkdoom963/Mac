from mas.config import ScenarioConfig
from mas.sim.simulation import Simulation

MODES = (
    ("base(lf=3,cancel=0)", False, 3),
    ("cancel(lf=3,cancel=1)", True, 3),
    ("lf5(lf=5,cancel=0)", False, 5),
    ("both(lf=5,cancel=1)", True, 5),
)
MECHS = ("centralized", "contract_net", "auction")

for loss in (0.0, 0.05, 0.10):
    for label, cancel, lf in MODES:
        by_m = {}
        for mech in MECHS:
            dups = cancels = dead = done = total = 0
            for s in range(40, 60):
                cfg = ScenarioConfig(
                    allocation=mech, assign_ack=True, order_ack=True,
                    task_cancel=cancel, liveness_factor=lf,
                    loss_prob=loss, n_tasks=40, seed=s,
                )
                sim = Simulation(cfg, [])
                m = sim.run()
                dups += m["duplicate_completions"]
                cancels += m["cancels"]
                done += m["tasks_done"]
                total += m["tasks_total"]
                dead += sum(
                    1 for e in sim.system.env.tracer.events
                    if e.get("kind") == "robot_declared_dead"
                )
            by_m[mech] = (dups, cancels, dead, done, total)
        tot_d = sum(v[0] for v in by_m.values())
        tot_c = sum(v[1] for v in by_m.values())
        tot_dead = sum(v[2] for v in by_m.values())
        tot_done = sum(v[3] for v in by_m.values())
        tot_all = sum(v[4] for v in by_m.values())
        c_str = str(by_m["centralized"][:3])
        cn_str = str(by_m["contract_net"][:3])
        a_str = str(by_m["auction"][:3])
        print(
            f"loss={loss:.2f} {label:22s} | C:{c_str:12s} CN:{cn_str:12s} A:{a_str:12s} "
            f"| dup={tot_d:2d} cancels={tot_c:2d} false_dead={tot_dead:2d} done={tot_done}/{tot_all}"
        )