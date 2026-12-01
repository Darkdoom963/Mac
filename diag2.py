from mas.config import ScenarioConfig
from mas.sim.simulation import Simulation

# Часть 1: монитор против мира (шаги 7-9), без потерь
cfg = ScenarioConfig(allocation="auction", n_tasks=30, seed=42)
m = Simulation(cfg, []).run()
late = round((1 - m["deadline_met_ratio"]) * m["tasks_total"])
print("violations:", m["violations"], "| просрочено по миру:", late,
      "| выполнено:", m["tasks_done"])
print()

# Часть 2: откуда берётся дубль (auction, seed 44, потери 0.1)
cfg = ScenarioConfig(allocation="auction", assign_ack=True, order_ack=True,
                     loss_prob=0.1, n_tasks=40, seed=44)
sim = Simulation(cfg, [])
world = sim.system.env.world
dups = []
orig = world.on_completed


def spy(tid, rid, now):
    first = orig(tid, rid, now)
    if not first:
        dups.append((tid, rid, now))
    return first


world.on_completed = spy
m = sim.run()
print("dup =", m["duplicate_completions"], "события (задача, кто, тик):", dups)
for tid in sorted({d[0] for d in dups}):
    print(tid, world.tasks[tid].history)
print("dead в конце прогона:", sim.system.dispatcher.dead)