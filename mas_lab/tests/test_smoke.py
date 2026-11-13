import dataclasses

import pytest

from mas.config import ScenarioConfig
from mas.core.message import Message
from mas.core.types import Performative, Topic
from mas.faults.injectors import RobotBreakdown
from mas.sim.builder import build_system
from mas.sim.simulation import Simulation
from mas.spec import WAREHOUSE_SPEC

BASE = ScenarioConfig(n_tasks=12, n_robots=3, seed=1, max_ticks=1500)


def test_spec_is_valid():
    assert WAREHOUSE_SPEC.validate() == []


@pytest.mark.parametrize("alloc", ["centralized", "contract_net"])
def test_all_tasks_done(alloc):
    m = Simulation(dataclasses.replace(BASE, allocation=alloc)).run()
    assert m["tasks_done"] == BASE.n_tasks
    assert m["duplicate_completions"] == 0


def test_deterministic():
    assert Simulation(BASE).run() == Simulation(BASE).run()


def test_cnp_costs_more_messages():
    c = Simulation(dataclasses.replace(BASE, allocation="centralized")).run()
    n = Simulation(dataclasses.replace(BASE, allocation="contract_net")).run()
    assert n["messages_sent"] > c["messages_sent"]


def test_bus_blocks_forbidden_channel():
    s = build_system(BASE)
    msg = Message("order_source", "robot_1", Performative.REQUEST, Topic.TASK_ASSIGN)
    assert s.env.bus.send(msg, 0) is False
    assert s.env.bus.stats.blocked == 1


def test_robot_failure_is_recovered():
    m = Simulation(BASE, [RobotBreakdown("robot_1", 30)]).run()
    assert m["robots_broken"] == 1
    assert m["tasks_done"] == BASE.n_tasks