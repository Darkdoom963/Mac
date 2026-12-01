from mas.config import ScenarioConfig
from mas.sim.simulation import Simulation


def run(mech, **kw):
    return Simulation(ScenarioConfig(allocation=mech, **kw), []).run()


def test_auction_completes_all_without_duplicates():
    m = run("auction")
    assert m["tasks_done"] == m["tasks_total"]
    assert m["duplicate_completions"] == 0


def test_auction_invites_fewer_than_contract_net():
    a, c = run("auction"), run("contract_net")
    assert a["messages_by_topic"].get("task.cfp", 0) < c["messages_by_topic"].get("task.cfp", 0)
    assert a["messages_by_topic"].get("task.reject", 0) <= c["messages_by_topic"].get("task.reject", 0)


def test_cost_metrics_present():
    m = run("centralized")
    assert m["coordination_cost"] > 0
    assert m["assign_latency_mean"] is not None