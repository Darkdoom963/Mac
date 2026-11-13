from __future__ import annotations

from typing import Any, Dict, List, Optional

from ..domain.tasks import TaskStatus


def _mean(xs: List[float]) -> Optional[float]:
    return sum(xs) / len(xs) if xs else None


def _jain(xs: List[float]) -> float:
    """Индекс справедливости Джайна: 1.0 = полностью равномерно, 1/n = всё у одного."""
    s2 = sum(x * x for x in xs)
    return (sum(xs) ** 2) / (len(xs) * s2) if s2 > 0 else 1.0


def compute_metrics(system, ticks: int) -> Dict[str, Any]:
    env = system.env
    stats = env.bus.stats
    recs = list(env.world.tasks.values())
    done = [r for r in recs if r.status == TaskStatus.DONE]
    flow = sorted(r.completed_at - r.desc.created_at for r in done)
    on_time = [r for r in done if r.completed_at <= r.desc.deadline]
    robots = list(system.robots.values())
    mgr = system.charger_manager

    violations: Dict[str, int] = {}
    for v in system.monitor.violations:
        violations[v["constraint"]] = violations.get(v["constraint"], 0) + 1

    return {
        "mechanism": env.allocation.name,
        "conflict_policy": env.conflict_policy.name,
        "seed": env.cfg.seed,
        "ticks": ticks,
        # --- результат
        "tasks_total": len(recs),
        "tasks_done": len(done),
        "completion_ratio": len(done) / len(recs) if recs else 0.0,
        "makespan": max((r.completed_at for r in done), default=None),
        "mean_flow_time": _mean(flow),
        "p95_flow_time": flow[min(len(flow) - 1, int(0.95 * len(flow)))] if flow else None,
        "deadline_met_ratio": len(on_time) / len(recs) if recs else 0.0,
        # --- стоимость координации
        "messages_sent": stats.sent,
        "messages_per_done_task": stats.sent / len(done) if done else None,
        "messages_dropped": stats.dropped,
        "messages_blocked": stats.blocked,
        "payload_bytes": stats.payload_bytes,
        "messages_by_topic": dict(stats.by_topic),
        # --- роботы и справедливость
        "robots_broken": sum(1 for r in robots if r.phase.value == "broken"),
        "mean_utilization": _mean([r.busy_ticks / max(ticks, 1) for r in robots]),
        "fairness_jain_tasks": _jain([float(r.tasks_done) for r in robots]),
        "total_distance": sum(r.distance for r in robots),
        "charge_wait_mean": _mean([float(w) for w in mgr.wait_times]),
        "charge_grants": len(mgr.wait_times),
        # --- надёжность
        "duplicate_completions": env.world.duplicate_completions,
        "route_planner_calls": env.tools.route_planner.calls,
        "violations": violations,
    }