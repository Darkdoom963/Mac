from mas.config import ScenarioConfig
from mas.sim.simulation import Simulation


def run(mech, order_ack, loss, seed):
    cfg = ScenarioConfig(allocation=mech, assign_ack=True, order_ack=order_ack,
                         task_cancel=True, loss_prob=loss, n_tasks=40, seed=seed)
    return Simulation(cfg, []).run()


def test_order_ack_is_quiet_without_loss():
    for mech in ("centralized", "contract_net", "auction"):
        m = run(mech, True, 0.0, 42)
        assert m["tasks_done"] == m["tasks_total"]
        assert m["order_resends"] == 0
        assert m["cancels"] == 0
        assert m["duplicate_completions"] == 0


def test_order_ack_helps_under_loss():
    for mech in ("centralized", "auction"):
        off = sum(run(mech, False, 0.1, s)["completion_ratio"] for s in range(42, 45))
        runs = [run(mech, True, 0.1, s) for s in range(42, 45)]
        on = sum(m["completion_ratio"] for m in runs)
        assert on > off
        assert all(m["order_gave_up"] == 0 for m in runs)
        assert all(m["duplicate_completions"] == 0 for m in runs)