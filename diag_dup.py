from mas.config import ScenarioConfig
from mas.sim.simulation import Simulation

for mech in ("centralized", "contract_net", "auction"):
    for seed in range(42, 45):
        cfg = ScenarioConfig(allocation=mech, assign_ack=True, order_ack=True,
                             loss_prob=0.1, n_tasks=40, seed=seed)
        sim = Simulation(cfg, [])
        m = sim.run()
        c = sim.system.monitor.counters
        twice = {}
        for tid, rec in sim.system.env.world.tasks.items():
            starters = {h[2] for h in rec.history if h[1] == "started"}
            if len(starters) > 1:
                twice[tid] = [h for h in rec.history]
        print(f"{mech:13s} seed={seed} done={m['tasks_done']}/{m['tasks_total']} "
              f"dup={m['duplicate_completions']} ticks={m['ticks']} "
              f"robot_dead={c.get('robot_dead', 0)} reassigned={c.get('task_reassigned', 0)} "
              f"resends={m['resends']} order_resends={m['order_resends']}")
        for tid, hist in twice.items():
            print("   начата разными роботами:", tid, hist)