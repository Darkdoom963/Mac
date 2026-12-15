from __future__ import annotations

from .base import AllocationMechanism


class CentralizedAllocation(AllocationMechanism):
    """Централизованная диспетчеризация: диспетчер сам выбирает робота с минимальным
    прогнозом времени завершения по своим (возможно, устаревшим) данным."""
    name = "centralized"

    def dispatcher_on_task(self, d, task, now):
        best = None
        for rid in d.candidate_robots(task):
            f = d.estimate_finish(rid, task, now)
            if f is not None and (best is None or (f, rid) < best):
                best = (f, rid)
        if best is None:
            d.defer(task)
        else:
            d.assign(task, best[1])