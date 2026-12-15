from mas.config import ScenarioConfig
from mas.core.types import Role as R, Topic as T
from mas.mechanisms.negotiation.spec_ext import NEG_SPEC
from mas.spec import WAREHOUSE_SPEC


def allowed(spec):
    return {(c.src, c.dst, t) for c in spec.channels for t in c.topics}


def test_neg_spec_valid():
    assert NEG_SPEC.validate() == []


def test_seven_topics_allowed():
    a = allowed(NEG_SPEC)
    for t in (T.CHARGE_REQUEST, T.CHARGE_ARRIVED, T.CHARGE_RELEASE, T.ROBOT_STATE):
        assert (R.ROBOT, R.CHARGER_MANAGER, t) in a
    for t in (T.CHARGE_GRANT, T.CHARGE_WAIT, T.CHARGE_PREEMPT, T.CHARGE_SANCTION):
        assert (R.CHARGER_MANAGER, R.ROBOT, t) in a


def test_lab12_spec_untouched():
    a = allowed(WAREHOUSE_SPEC)
    assert (R.CHARGER_MANAGER, R.ROBOT, T.CHARGE_WAIT) not in a
    assert (R.ROBOT, R.CHARGER_MANAGER, T.CHARGE_ARRIVED) not in a
    assert len(WAREHOUSE_SPEC.rules) == 9


def test_other_channels_unchanged():
    old = {c.name: c for c in WAREHOUSE_SPEC.channels}
    new = {c.name: c for c in NEG_SPEC.channels}
    assert set(old) == set(new)
    for n in old:
        if n not in ("charge_req", "charge_resp"):
            assert old[n] == new[n]


def test_idle_consume_default_keeps_lab12():
    assert ScenarioConfig().idle_consume == 0.0