import math

from experiments import mean_ci, paired, run_grid, summarize
from mas.config import ScenarioConfig


def test_mean_ci_known_values():
    m, h, n = mean_ci([1.0, 2.0, 3.0])
    assert m == 2.0 and n == 3
    assert abs(h - 4.303 / math.sqrt(3)) < 1e-9


def test_mean_ci_ignores_none_and_single():
    assert mean_ci([None, None]) == (None, None, 0)
    m, h, n = mean_ci([5.0, None])
    assert m == 5.0 and h is None and n == 1


def test_small_grid_pipeline():
    raw = run_grid(ScenarioConfig(n_tasks=10), ["centralized", "auction"],
                   [3], [0.5], [0.0], 2, verbose=False)
    assert len(raw) == 4
    assert len(summarize(raw)) == 2
    p = paired(raw, "centralized")
    assert p and all(r["mechanism"] == "auction" for r in p)