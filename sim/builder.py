from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional

from ..agents.charger_manager import ChargerManager
from ..agents.dispatcher import Dispatcher
from ..agents.monitor import Monitor
from ..agents.order_source import OrderSource
from ..agents.robot import Robot
from ..config import ScenarioConfig
from ..core.agent import BaseAgent
from ..core.bus import MessageBus
from ..core.tracer import Tracer
from ..domain.tools import ToolBox
from ..domain.world import ChargingStation, World
from ..env import Environment
from ..mechanisms.allocation import create_allocation
from ..mechanisms.negotiation import create_conflict_policy
from ..spec import WAREHOUSE_SPEC, MASSpec


@dataclass
class System:
    env: Environment
    agents: List[BaseAgent]          # порядок в списке = порядок обработки в тике
    order_source: OrderSource
    dispatcher: Dispatcher
    charger_manager: ChargerManager
    monitor: Monitor
    robots: Dict[str, Robot]


def build_system(cfg: ScenarioConfig, spec: Optional[MASSpec] = None,
                 robot_factory: Optional[Callable[..., Robot]] = None,
                 manager_factory: Optional[Callable[..., ChargerManager]] = None) -> System:
    """robot_factory(rid, env, **kwargs) и manager_factory(id, env, monitor_id=...) нужны ЛР3;
    по умолчанию собирается система ЛР1-2."""
    spec = spec or WAREHOUSE_SPEC
    make_robot = robot_factory or Robot
    make_manager = manager_factory or ChargerManager
    tracer = Tracer()
    # отдельные генераторы случайных чисел: поток заявок (seed), шина (seed+1), роботы (seed+2)
    bus = MessageBus(tracer, random.Random(cfg.seed + 1), spec.channels,
                     cfg.latency, cfg.loss_prob)

    stations = [
        ChargingStation(f"S{i + 1}", (0, (i + 1) * cfg.height // (cfg.n_chargers + 1)),
                        cfg.charger_capacity)
        for i in range(cfg.n_chargers)
    ]
    world = World(cfg.width, cfg.height, stations)

    env = Environment(
        cfg=cfg, spec=spec, rng=random.Random(cfg.seed),
        tracer=tracer, bus=bus,
        world=world, tools=ToolBox(),
        allocation=create_allocation(cfg.allocation),
        conflict_policy=create_conflict_policy(cfg.conflict_policy),
    )

    monitor = Monitor("monitor", env)
    dispatcher = Dispatcher("dispatcher", env, "order_source", monitor_id="monitor")
    source = OrderSource("order_source", env, "dispatcher")
    manager = make_manager("charger_mgr", env, monitor_id="monitor")

    rr = random.Random(cfg.seed + 2)
    robots: Dict[str, Robot] = {}
    for i in range(cfg.n_robots):
        rid = f"robot_{i + 1}"
        robots[rid] = make_robot(
            rid, env,
            pos=(rr.randrange(cfg.width), rr.randrange(cfg.height)),
            battery=rr.uniform(60, 100),
            speed=rr.choice(cfg.robot_speeds),
            capacity=cfg.robot_capacity * rr.uniform(0.7, 1.3),
            dispatcher_id="dispatcher",
            charger_manager_id="charger_mgr",
            hb_offset=i % cfg.heartbeat_period,
        )

    agents: List[BaseAgent] = [source, dispatcher, manager, *robots.values(), monitor]
    return System(env, agents, source, dispatcher, manager, monitor, robots)