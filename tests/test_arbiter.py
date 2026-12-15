import json
from dataclasses import replace

import pytest

from mas.config import ScenarioConfig
from mas.mechanisms.negotiation.arbiter import neg_config
from mas.mechanisms.negotiation.conditions import CONDITIONS, build_condition
from mas.mechanisms.negotiation.config import NegotiationConfig
from mas.mechanisms.negotiation.core import ChargingArbiterCore
from mas.mechanisms.negotiation.policy import make_policy
from mas.mechanisms.negotiation.types import ChargeTopic as T
from mas.sim.simulation import Simulation


def _run(cond, seed=1, n=8, T_=500, lam=0.15, frac=0.5, idle=0.01):
    cfg = ScenarioConfig(seed=seed, n_robots=n, n_tasks=int(lam * T_), arrival_rate=lam,
                         max_ticks=T_, charger_capacity=1, consume_per_cell=0.8,
                         idle_consume=idle)
    base = replace(NegotiationConfig(), selfish_frac=frac)
    system, rf = build_condition(cfg, cond, base)
    m = Simulation(cfg, system=system).run()
    return system, rf, m


@pytest.mark.parametrize("cond", CONDITIONS)
def test_no_blocked_no_physical_r11(cond):
    system, rf, m = _run(cond)
    assert m["messages_blocked"] == 0
    assert rf.physical_r11(1) == 0
    assert m["charge_grants"] > 0
    assert sum(rf.ledger.values()) > 0          # зарядка реально происходила


def test_none_condition_equals_lr2():
    ref = Simulation(ScenarioConfig(seed=7, n_robots=8, n_tasks=60)).run()
    cfg = ScenarioConfig(seed=7, n_robots=8, n_tasks=60)
    system, _ = build_condition(cfg, "none", replace(NegotiationConfig(), selfish_frac=0.0))
    new = Simulation(cfg, system=system).run()
    assert json.dumps(new, default=str, sort_keys=True) == \
        json.dumps(ref, default=str, sort_keys=True)


def test_full_sanctions_selfish_fcfs_does_not():
    system, _, _ = _run("full", frac=1.0)
    assert system.charger_manager.core.stats["sanction_overstay"] > 0
    system, _, _ = _run("fcfs", frac=1.0)
    assert system.charger_manager.core.stats["sanction_overstay"] == 0


def test_neg_config_units():
    cfg = ScenarioConfig(charger_capacity=1)
    k = neg_config(cfg)
    assert (k.n_slots, k.charge_rate, k.soc_target, k.alive_timeout) == (1, 5.0, 0.95, 15)


def _core(policy="full"):
    k = NegotiationConfig()
    return ChargingArbiterCore(make_policy(policy, k), k)


def test_verify_uses_vburn():
    req = dict(battery=25.0, cap=100.0, burn=1.6, eta=5, need=55.0)
    c = _core()
    c.observe(1, 10, 40.0)
    c.on_message(T.REQUEST, 1, dict(req, vburn=0.0), 15)
    assert c.stats["false_claim"] == 1          # 25 < 40 - 10
    c = _core()
    c.observe(1, 10, 40.0)
    c.on_message(T.REQUEST, 1, dict(req), 15)   # без vburn: est = 40 - 1.6*5 = 32
    assert c.stats["false_claim"] == 0


def test_honest_claim_not_flagged():
    c = _core()
    c.observe(1, 10, 40.0)
    c.on_message(T.REQUEST, 1, dict(battery=40.0, cap=100.0, burn=1.6, eta=5,
                                    need=55.0, vburn=0.0), 10)
    assert c.stats["false_claim"] == 0