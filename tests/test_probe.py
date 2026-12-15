from types import SimpleNamespace as NS
from mas.agents.robot import Phase
from mas.mechanisms.negotiation.probe import NegProbe
from mas.experiments.lr3_full import run_one


def _sys(phases, occ=None):
    robots = {f"robot_{i + 1}": NS(phase=p) for i, p in enumerate(phases)}
    return NS(robots=robots, charger_manager=NS(occupancy=occ or {}))


def test_probe_detects_double_charging():
    p = NegProbe(capacity=1)
    s = _sys([Phase.CHARGING, Phase.CHARGING])
    p.on_tick(s, 0)
    p.on_tick(s, 1)
    assert p.v11 == 2 and p.max_charging == 2 and p.busy == 2


def test_probe_wait_episode_and_censoring():
    p = NegProbe()
    s = _sys([Phase.WAIT_CHARGE, Phase.TO_CHARGER])
    for t in range(5):
        p.on_tick(s, t)
    s.robots["robot_1"].phase = Phase.CHARGING
    p.on_tick(s, 5)
    assert p.waits["robot_1"] == [5]
    s.robots["robot_2"].phase = Phase.BROKEN
    p.on_tick(s, 6)
    assert p.cens["robot_2"] == [6] and p.dead_ticks == 1


def test_probe_r13_bound():
    p = NegProbe(wait_bound=10)
    s = _sys([Phase.WAIT_CHARGE])
    for t in range(15):
        p.on_tick(s, t)
    assert p.v13 == 4          # такты 11..14


def test_probe_r12_streak():
    p = NegProbe(hold_bound=3)
    s = _sys([Phase.CHARGING])
    for t in range(6):
        p.on_tick(s, t)
    assert p.v12 == 3          # серия 4, 5, 6 > 3


def test_probe_ghost_and_starve():
    p = NegProbe()
    s = _sys([Phase.BROKEN, Phase.WAIT_CHARGE], occ={"c1": {"robot_1": 99}})
    p.on_tick(s, 0)
    assert p.ghost == 1 and p.demand_idle == 1 and p.busy == 0


def test_run_one_smoke_none_and_full():
    for cond in ("none", "full"):
        r = run_one(cond, seed=3, n=6, lam=0.15, T=300, frac=0.25)
        assert r["blocked"] == 0 and r["viol_R11_phys"] == 0
        assert r["robot_ticks_over"] == 0 and r["ticks"] > 0
        assert 0.0 <= r["slot_util"] <= 1.0 and 0.0 <= r["dead_frac"] <= 1.0


def test_nolook_has_no_pregrants():
    r = run_one("fcfs-nolook", seed=3, n=6, lam=0.15, T=300, frac=0.0)
    assert r["pregrants"] == 0