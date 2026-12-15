from types import SimpleNamespace as NS
from mas.agents.monitor import DEFAULT_CONSTRAINTS
from mas.agents.robot import Phase
from mas.config import ScenarioConfig
from mas.mechanisms.negotiation.conditions import build_condition
from mas.mechanisms.negotiation.config import NegotiationConfig
from mas.mechanisms.negotiation.constraints import NEG_CONSTRAINTS, install_neg_constraints
from mas.mechanisms.negotiation.probe import NegProbe
from mas.sim.simulation import Simulation


def _cfg(ticks):
    return ScenarioConfig(seed=1, n_robots=4, n_tasks=10, arrival_rate=0.15,
                          max_ticks=ticks, charger_capacity=1)


def test_constraint_matches_only_its_code():
    ev = {"event": "neg_invariant", "codes": ["R12"], "n": 1, "t": 5}
    assert NEG_CONSTRAINTS["R12"](ev) is not None
    for c in ("R11", "R13", "R14"):
        assert NEG_CONSTRAINTS[c](ev) is None
    assert NEG_CONSTRAINTS["R12"]({"event": "charge_grant"}) is None


def test_install_does_not_touch_defaults():
    system, _ = build_condition(_cfg(20), "fcfs", NegotiationConfig())
    install_neg_constraints(system)
    assert "R11" in system.monitor.constraints
    assert "R11" not in DEFAULT_CONSTRAINTS


def test_monitor_receives_core_violation_through_bus():
    system, _ = build_condition(_cfg(40), "fcfs", NegotiationConfig())
    install_neg_constraints(system)
    system.charger_manager.core.invariant_violations = lambda now: ["R13: test"]
    Simulation(_cfg(40), system=system).run()
    assert any(v["constraint"] == "R13" for v in system.monitor.violations)


def test_probe_death_phase():
    p = NegProbe()
    s = NS(robots={"robot_1": NS(phase=Phase.TO_PICKUP)}, charger_manager=NS(occupancy={}))
    p.on_tick(s, 0)
    s.robots["robot_1"].phase = Phase.BROKEN
    p.on_tick(s, 1)
    p.on_tick(s, 2)
    assert p.death_phase["TO_PICKUP"] == 1 and p.death_t["robot_1"] == 1


def test_probe_r14_state():
    p = NegProbe(rep_min=0.2)
    core = NS(rep=NS(get=lambda rid: 1.5))
    s = NS(robots={"robot_1": NS(phase=Phase.IDLE)},
           charger_manager=NS(occupancy={}, core=core))
    p.on_tick(s, 0)
    assert p.v14 == 1
    core.rep = NS(get=lambda rid: 0.5)
    p.on_tick(s, 1)
    assert p.v14 == 1