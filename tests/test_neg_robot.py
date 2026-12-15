import json
from dataclasses import replace

from mas.agents.robot import Phase
from mas.config import ScenarioConfig
from mas.core.types import Topic
from mas.mechanisms.negotiation.config import NegotiationConfig
from mas.mechanisms.negotiation.neg_robot import RobotFactory
from mas.sim.builder import build_system
from mas.sim.simulation import Simulation


def _dump(m):
    return json.dumps(m, default=str, sort_keys=True)


def _robots(system):
    return list(system.robots.values())      # System.robots: {id: Robot}


def _sys(seed=2, n=12, frac=0.5, **cfg_kw):
    cfg = ScenarioConfig(seed=seed, n_robots=n, **cfg_kw)
    f = RobotFactory(seed, replace(NegotiationConfig(), selfish_frac=frac))
    return cfg, build_system(cfg, robot_factory=f)


def test_none_without_selfish_equals_lr2():
    ref = Simulation(ScenarioConfig(seed=7, n_robots=8, n_tasks=60)).run()
    cfg, system = _sys(seed=7, n=8, frac=0.0, n_tasks=60)
    new = Simulation(cfg, system=system).run()
    assert _dump(new) == _dump(ref)


def test_selfish_flags_deterministic():
    a = [r.selfish for r in _robots(_sys(seed=3)[1])]
    b = [r.selfish for r in _robots(_sys(seed=3)[1])]
    assert a == b
    assert len({tuple(r.selfish for r in _robots(_sys(seed=s)[1]))
                for s in range(6)}) > 1


def test_fleet_unchanged_by_factory():
    cfg, s_new = _sys(seed=5)
    s_old = build_system(ScenarioConfig(seed=5, n_robots=12))
    key = lambda s: [(r.pos, r.battery, r.speed, r.capacity) for r in _robots(s)]
    assert key(s_new) == key(s_old)


def test_selfish_frac_extremes():
    assert all(r.selfish for r in _robots(_sys(frac=1.0)[1]))
    assert not any(r.selfish for r in _robots(_sys(frac=0.0)[1]))


def test_idle_consume_depletes_waiting_robot():
    _, s = _sys(n=2, frac=0.0, idle_consume=2.0)
    r = _robots(s)[0]
    r.battery = 3.0
    r.act(0)                      # 3 -> 1, заряд < low_battery: заявка, WAIT_CHARGE
    assert r.phase == Phase.WAIT_CHARGE
    r.act(1)                      # 1 -> -1: отказ
    assert r.phase == Phase.BROKEN
    assert r.idle_burned == 4.0


def test_idle_zero_does_not_drain():
    _, s = _sys(n=2, frac=0.0)
    r = _robots(s)[0]
    r.battery = 80.0
    r.act(0)
    assert r.battery == 80.0 and r.idle_burned == 0.0


def test_selfish_holds_slot_after_target():
    cfg, s = _sys(n=2, frac=1.0)
    r = _robots(s)[0]
    sent = []
    r.send = lambda *a, **k: sent.append(a)
    r.phase, r.station = Phase.CHARGING, ("S0", (0, 0))
    r.battery = cfg.charge_target - 1.0
    for _ in range(15):           # 1-й такт достигает цели, ещё 14 держит
        r._charge()
    assert r.phase == Phase.CHARGING and not sent
    r._charge()                   # 16-й такт: selfish_hold=15 тактов после цели
    assert r.phase == Phase.IDLE
    assert [a[2] for a in sent] == [Topic.CHARGE_RELEASE]


def test_honest_releases_at_target():
    cfg, s = _sys(n=2, frac=0.0)
    r = _robots(s)[0]
    sent = []
    r.send = lambda *a, **k: sent.append(a)
    r.phase, r.station = Phase.CHARGING, ("S0", (0, 0))
    r.battery = cfg.charge_target - 1.0
    r._charge()
    assert r.phase == Phase.IDLE
    assert [a[2] for a in sent] == [Topic.CHARGE_RELEASE]


def test_selfish_understates_battery_in_request():
    for frac, factor in ((1.0, 0.5), (0.0, 1.0)):
        _, s = _sys(n=2, frac=frac)
        r = _robots(s)[0]
        r.battery = 40.0
        sent = []
        r.send = lambda *a, **k: sent.append(a)
        r._request_charge(0)
        assert sent[0][2] == Topic.CHARGE_REQUEST
        assert sent[0][3]["battery"] == round(40.0 * factor, 1)