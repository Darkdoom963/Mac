from dataclasses import replace
from mas.mechanisms.negotiation.config import NegotiationConfig
from mas.mechanisms.negotiation.core import ChargingArbiterCore
from mas.mechanisms.negotiation.policy import make_policy
from mas.mechanisms.negotiation.types import ChargeTopic as T, Claim
from mas.experiments.lr3_microworld import run

CFG = NegotiationConfig()


def mk(name):
    cfg = replace(CFG, policy=name)
    return ChargingArbiterCore(make_policy(name, cfg), cfg)


def req(core, rid, now, battery, burn=1.5, eta=5, need=40.0, slack=None):
    return core.on_message(T.REQUEST, rid, dict(battery=battery, cap=100.0, burn=burn, eta=eta,
                                                need=need, slack=slack), now)


def grants(outs):
    return [o.rid for o in outs if o.topic == T.GRANT]


def test_priority_beats_arrival_order():
    c = mk("full")
    req(c, 1, 0, 60); req(c, 2, 0, 10)
    assert grants(c.tick(0)) == [2]


def test_fcfs_respects_arrival_order():
    c = mk("fcfs")
    req(c, 1, 0, 60); req(c, 2, 1, 5)
    assert grants(c.tick(1)) == [1]


def test_grant_is_idempotent():
    c = mk("full")
    req(c, 1, 0, 30); c.tick(0)
    assert grants(req(c, 1, 3, 30)) == [1]


def test_aging_bound_prevents_starvation():
    c = mk("full")
    old = Claim(99, 0, 0, 90, 100, 1.5, 5, 40)
    fresh = Claim(100, 300, 300, 3, 100, 1.5, 3, 40, slack=0)
    assert c.policy.score(old, 300, 1.0) > c.policy.score(fresh, 300, 1.0)


def test_overstay_sanction_and_eviction():
    c = mk("full")
    req(c, 1, 0, 30, need=40); c.tick(0)
    c.observe(1, 1, 30, charging=True)
    outs = []
    for t in range(2, 25):
        outs += c.tick(t)
    s = [o for o in outs if o.topic == T.SANCTION]
    assert s and s[0].payload["evict"] and c.rep.get(1) < 1.0
    assert c.slots[0].is_free()


def test_no_sanction_policy_has_watchdog_only():
    c = mk("priority")
    req(c, 1, 0, 30, need=40); c.tick(0)
    c.observe(1, 1, 30, charging=True)
    outs = []
    for t in range(2, 30):
        outs += c.tick(t)
    assert not [o for o in outs if o.topic == T.SANCTION]
    assert c.slots[0].holder == 1           # без санкций слот удерживается


def test_no_show_frees_slot():
    c = mk("full")
    req(c, 1, 0, 30, eta=3); c.tick(0)
    for t in range(1, 30):
        c.tick(t)
    assert c.slots[0].is_free() and c.stats["viol_no_show"] == 1 and c.rep.get(1) < 1.0


def test_preemption_when_holder_is_safe():
    c = mk("full")
    req(c, 1, 0, 60, need=80); c.tick(0); c.observe(1, 1, 60, charging=True)
    req(c, 2, 2, 12, eta=3)                  # запас (12-4.5)/1.5 = 5 тактов, остаток слота 19
    outs = c.tick(2)
    assert [o.rid for o in outs if o.topic == T.PREEMPT] == [1]
    assert c.first_req[1] == 2 - CFG.preempt_credit          # кредит ограничен
    assert c._immune[1] > 2 and c._immune[2] > 2             # иммунитет против пинг-понга
    outs = c.on_message(T.RELEASE, 1, {"preempted": True}, 3)
    assert grants(outs) == [2]


def test_no_preemption_when_holder_is_critical():
    c = mk("full")
    req(c, 1, 0, 20); c.tick(0); c.observe(1, 1, 20, charging=True)   # SoC держателя ~0.24
    req(c, 2, 2, 12, eta=3)                                            # претендент годится
    assert not [o for o in c.tick(2) if o.topic == T.PREEMPT]


def test_no_preemption_for_hopeless_challenger():
    c = mk("full")
    req(c, 1, 0, 60, need=80); c.tick(0); c.observe(1, 1, 60, charging=True)
    req(c, 2, 2, 3, eta=3)                   # (3-4.5)/1.5 = -1: до станции не доедет
    assert not [o for o in c.tick(2) if o.topic == T.PREEMPT]


def test_false_claim_detected_and_corrected():
    c = mk("full")
    c.observe(1, 0, 80.0)
    req(c, 1, 1, 10.0)
    assert c.stats["false_claim"] == 1 and c.rep.get(1) < 1.0
    assert c.claims[1].battery > 70


def test_microworld_deterministic_and_safe():
    a = run("full", 6, 0.12, 0.05, seed=1, T_end=400)
    b = run("full", 6, 0.12, 0.05, seed=1, T_end=400)
    assert a == b and a["viol_R11"] == 0 and a["viol_R14"] == 0 and a["done"] > 0

def test_dead_claim_is_purged_and_cannot_preempt():
    c = mk("full-nopreempt")
    req(c, 1, 0, 30, need=400); c.tick(0)
    c.observe(1, 1, 30, charging=True)
    req(c, 2, 2, 6, eta=3)                 # робот 2 «умирает»: телеметрии и повторов нет
    for t in range(3, 40):
        c.tick(t)
    assert 2 not in c.claims and c.stats["purged_dead"] == 1

def test_client_pauses_with_hysteresis():
    from mas.mechanisms.negotiation.client import ChargeClient, RobotView
    c = ChargeClient(1, CFG)
    v = RobotView(40, 100, 1.4, 5)
    c.step(0, v)                                        # -> ASKING
    c.on_message(T.WAIT, {"pos": 3, "eta_wait": 60}, 1)
    assert c.accept_tasks(v) is False and c.paused
    c.on_message(T.WAIT, {"pos": 0, "eta_wait": 0}, 2)
    assert c.accept_tasks(v) is False                   # гистерезис: пауза до grant


def test_preempted_client_rerequests_immediately():
    from mas.mechanisms.negotiation.client import ChargeClient, RobotView
    c = ChargeClient(1, CFG)
    c.state = ChargeClient.CHARGING
    out = c.on_message(T.PREEMPT, {"by": 2}, 10)
    assert out[0][0] == T.RELEASE and c.state == ChargeClient.IDLE
    v = RobotView(60, 100, 1.4, 5)                      # SoC 0.6 > порога, но force_req
    assert not [x for x in c.step(11, v) if x[0] == T.REQUEST]   # cooldown 3 такта
    assert [x for x in c.step(14, v) if x[0] == T.REQUEST]


def test_lookahead_pregrant_and_promotion():
    c = mk("full-nopreempt")
    req(c, 1, 0, 30, need=40); c.tick(0)
    c.observe(1, 1, 30, charging=True)      # зарядка 10 тактов: 1..11
    req(c, 2, 2, 50, eta=6, need=20)
    assert grants(c.tick(2)) == []          # осталось 9 > eta
    assert grants(c.tick(5)) == [2]         # осталось 6 <= eta -> grant заранее
    assert c.slots[0].holder == 1
    c.on_message(T.RELEASE, 1, {"preempted": False}, 9)
    assert c.slots[0].reserved_for == 2 and c.slots[0].holder is None


def test_stale_release_keeps_new_claim():
    c = mk("full")
    req(c, 1, 0, 30); c.tick(0)
    c.observe(1, 1, 30, charging=True)
    c.on_message(T.RELEASE, 1, {"preempted": False}, 5)
    req(c, 1, 8, 20)
    c.on_message(T.RELEASE, 1, {"preempted": False}, 9)   # запоздавший дубликат
    assert 1 in c.claims


def test_margin_accounts_travel_energy():
    old = Claim(1, 0, 0, 5.0, 100.0, 0.2, 10.0, 40.0)                  # без tburn: прежняя формула
    new = Claim(1, 0, 0, 5.0, 100.0, 0.2, 10.0, 40.0, tburn=0.98)
    assert old.margin_at(0) > 0          # старая оценка: «запас есть»
    assert new.margin_at(0) < 0          # реально: до станции не доехать


def test_request_carries_travel_burn():
    from mas.mechanisms.negotiation.client import ChargeClient, RobotView
    c = ChargeClient(1, CFG)
    out = c.step(0, RobotView(40, 100, 1.4, 5, burn_idle=0.2, burn_travel=0.98))
    assert out[0][0] == T.REQUEST and out[0][1]["tburn"] == 0.98