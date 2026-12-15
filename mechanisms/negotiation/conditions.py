"""Сборка полной МАС для условий ЛР3."""
from __future__ import annotations

from typing import Optional

from ...sim.builder import build_system
from .arbiter import ChargerArbiter, neg_config
from .config import NegotiationConfig
from .neg_robot import RobotFactory
from .spec_ext import NEG_SPEC

CONDITIONS = ("none", "fcfs", "priority", "full",
              "full-norep", "full-nopreempt", "full-noverify", "full-nosanc")


def build_condition(cfg, condition: str, base: Optional[NegotiationConfig] = None):
    """none: менеджер ЛР2 (протокол ЛР2); остальные: ChargerArbiter с политикой."""
    if condition not in CONDITIONS:
        raise ValueError(f"условие {condition!r}, доступны {CONDITIONS}")
    ncfg = neg_config(cfg, base)
    rf = RobotFactory(cfg.seed, ncfg, protocol=(condition != "none"))
    mf = None
    if condition != "none":
        def mf(aid, env, monitor_id=None):
            return ChargerArbiter(aid, env, monitor_id=monitor_id,
                                  policy=condition, ncfg=ncfg)
    system = build_system(cfg, spec=NEG_SPEC, robot_factory=rf, manager_factory=mf)
    return system, rf