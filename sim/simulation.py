from __future__ import annotations

from typing import Any, Dict, List, Optional

from ..agents.robot import Phase
from ..config import ScenarioConfig
from ..domain.tasks import TaskStatus
from ..faults.injectors import FaultInjector
from .builder import System, build_system
from .metrics import compute_metrics


class Simulation:
    def __init__(self, cfg: ScenarioConfig,
                 injectors: Optional[List[FaultInjector]] = None,
                 system: Optional[System] = None) -> None:
        self.cfg = cfg
        self.system: System = system if system is not None else build_system(cfg)
        self.injectors = injectors or []
        for inj in self.injectors:
            inj.install(self.system)
        self.ticks = 0
        self.metrics: Dict[str, Any] = {}

    def _finished(self) -> bool:
        s = self.system
        if s.order_source.generated < self.cfg.n_tasks:
            return False
        tasks = s.env.world.tasks.values()
        if all(r.status in (TaskStatus.DONE, TaskStatus.FAILED) for r in tasks):
            return True
        # все роботы сломаны: дальше ничего не изменится
        return all(r.phase == Phase.BROKEN for r in s.robots.values())

    def run(self) -> Dict[str, Any]:
        env = self.system.env
        now = 0
        for now in range(self.cfg.max_ticks):
            env.now = now
            env.tracer.now = now
            for inj in self.injectors:
                inj.on_tick(self.system, now)
            env.bus.deliver(now)
            for agent in self.system.agents:
                agent.step(now)
            if self._finished():
                break
        self.ticks = now + 1
        self.metrics = compute_metrics(self.system, self.ticks)
        return self.metrics