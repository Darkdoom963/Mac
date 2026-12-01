from __future__ import annotations

import argparse
import dataclasses
import os
from typing import Any, Dict, List

from mas.config import ScenarioConfig
from mas.faults.injectors import parse_fault
from mas.mechanisms.allocation import ALLOCATION_MECHANISMS
from mas.mechanisms.negotiation import CONFLICT_POLICIES
from mas.sim.simulation import Simulation

KEYS = ["tasks_done", "completion_ratio", "makespan", "mean_flow_time",
        "deadline_met_ratio", "messages_sent", "messages_per_done_task",
        "mean_utilization", "fairness_jain_tasks", "charge_wait_mean",
        "robots_broken", "duplicate_completions", "cancels",
        "alloc_messages", "assign_latency_mean", "defers", "coordination_cost"]


def fmt(x: Any) -> str:
    if x is None:
        return "—"
    return f"{x:.2f}" if isinstance(x, float) else str(x)


def make_cfg(a) -> ScenarioConfig:
    """Конфиг из JSON (если задан) с переопределением параметрами командной строки."""
    cfg = ScenarioConfig.from_json(a.scenario) if a.scenario else ScenarioConfig()
    overrides = dict(allocation=a.allocation, conflict_policy=a.conflict_policy,
                     n_robots=a.robots, n_tasks=a.tasks, seed=a.seed, loss_prob=a.loss)
    overrides = {k: v for k, v in overrides.items() if v is not None}
    return dataclasses.replace(cfg, **overrides)


def run_one(a) -> None:
    cfg = make_cfg(a)
    sim = Simulation(cfg, [parse_fault(f) for f in a.fault])
    m = sim.run()
    print(f"\n=== {cfg.allocation} / {cfg.conflict_policy} (seed={cfg.seed}) ===")
    for k in KEYS:
        print(f"{k:28s} {fmt(m[k])}")
    print(f"{'violations':28s} {m['violations']}")
    print(f"{'messages_by_topic':28s} {m['messages_by_topic']}")

    os.makedirs(a.out, exist_ok=True)
    if a.trace:
        path = os.path.join(a.out, "trace.jsonl")
        sim.system.env.tracer.dump_jsonl(path)
        print("Трасса:", path)
    if a.viz:
        from mas.viz.diagrams import save_communication_graph   # часть 6
        path = os.path.join(a.out, f"comm_{cfg.allocation}.png")
        save_communication_graph(sim.system, path)
        print("Граф коммуникаций:", path)


def compare(a) -> None:
    base = make_cfg(a)
    rows: List[Dict[str, Any]] = []
    for name in ALLOCATION_MECHANISMS:
        runs = []
        for s in range(a.seeds):
            cfg = dataclasses.replace(base, allocation=name, seed=base.seed + s)
            runs.append(Simulation(cfg, [parse_fault(f) for f in a.fault]).run())
        row: Dict[str, Any] = {"mechanism": name}
        for k in KEYS:
            vals = [r[k] for r in runs if r[k] is not None]
            row[k] = sum(vals) / len(vals) if vals else None
        rows.append(row)

    print(f"\nСравнение механизмов (среднее по {a.seeds} seed)")
    print(f"{'metric':28s}" + "".join(f"{r['mechanism']:>16s}" for r in rows))
    for k in KEYS:
        print(f"{k:28s}" + "".join(f"{fmt(r[k]):>16s}" for r in rows))


def main() -> None:
    p = argparse.ArgumentParser(description="Склад-МАС (ЛР1)")
    p.add_argument("--scenario", help="путь к JSON-сценарию, например scenarios/default.json")
    p.add_argument("--allocation", choices=list(ALLOCATION_MECHANISMS))
    p.add_argument("--conflict-policy", dest="conflict_policy",
                   choices=list(CONFLICT_POLICIES))
    p.add_argument("--robots", type=int)
    p.add_argument("--tasks", type=int)
    p.add_argument("--seed", type=int)
    p.add_argument("--loss", type=float, help="вероятность потери сообщения (0..1)")
    p.add_argument("--fault", action="append", default=[],
                   help="breakdown:robot_2@50 | tool_outage:30-80 (можно несколько раз)")
    p.add_argument("--compare", action="store_true", help="сравнить все механизмы")
    p.add_argument("--seeds", type=int, default=5, help="число прогонов для --compare")
    p.add_argument("--trace", action="store_true", help="сохранить трассу в out/trace.jsonl")
    p.add_argument("--viz", action="store_true", help="нарисовать граф коммуникаций")
    p.add_argument("--out", default="out", help="папка для артефактов")
    a = p.parse_args()
    compare(a) if a.compare else run_one(a)


if __name__ == "__main__":
    main()