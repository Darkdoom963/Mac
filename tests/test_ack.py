from mas.config import ScenarioConfig
from mas.sim.simulation import Simulation


def run(mech, ack, loss, seed):
    return Simulation(ScenarioConfig(allocation=mech, assign_ack=ack,
                                     loss_prob=loss, n_tasks=40, seed=seed), []).run()


def test_ack_changes_nothing_without_loss():
    for mech in ("centralized", "contract_net", "auction"):
        m = run(mech, True, 0.0, 42)
        assert m["tasks_done"] == m["tasks_total"]
        assert m["resends"] == 0
        assert m["duplicate_completions"] == 0


def test_ack_helps_under_loss():
    for mech in ("centralized", "contract_net"):
        off = sum(run(mech, False, 0.1, s)["completion_ratio"] for s in range(42, 47))
        on = sum(run(mech, True, 0.1, s)["completion_ratio"] for s in range(42, 47))
        assert on >= off