from __future__ import annotations
import math, random
from collections import Counter, defaultdict, deque
from dataclasses import dataclass, field, replace
from typing import Optional

from mas.mechanisms.negotiation.client import ChargeClient, RobotView
from mas.mechanisms.negotiation.config import NegotiationConfig
from mas.mechanisms.negotiation.core import ChargingArbiterCore
from mas.mechanisms.negotiation.policy import make_policy

Q_MAX = 4


@dataclass
class SimRobot:
    rid: int
    speed: int
    selfish: bool
    eta: int
    burn_w: float
    burn_i: float
    batt: float
    client: Optional[ChargeClient] = None
    cap: float = 100.0
    mode: str = "work"        # work | travel | dock_wait | charging | dead
    left: int = 0
    cur: Optional[dict] = None
    queue: list = field(default_factory=list)
    hold: int = 0
    need_t: Optional[int] = None
    accept: bool = True
    done: int = 0


def jain(xs):
    xs = list(xs)
    s2 = sum(x * x for x in xs)
    return (sum(xs) ** 2) / (len(xs) * s2) if s2 > 0 else 1.0


def _adv(robots, waits, waits_c):
    """Отношение среднего ожидания честных к эгоистам с учётом умерших в очереди."""
    def m(flag):
        xs = [w for r in robots if r.selfish == flag for w in waits[r.rid] + waits_c[r.rid]]
        return sum(xs) / len(xs) if xs else 0.0
    ms = m(True)
    return m(False) / ms if ms > 0 else 1.0


def run(policy: str, n: int, lam: float, p_loss: float, seed: int,
        T_end: int = 1500, cfg: Optional[NegotiationConfig] = None,
        debug: bool = False) -> dict:
    cfg = replace(cfg or NegotiationConfig(), policy=policy)
    # R9: три независимых генератора
    rng_t = random.Random(seed * 3 + 1)
    rng_b = random.Random(seed * 3 + 2)
    rng_r = random.Random(seed * 3 + 3)

    core = ChargingArbiterCore(make_policy(policy, cfg), cfg) if policy != "none" else None
    robots: list[SimRobot] = []
    for i in range(n):
        sp = rng_r.choice([1, 2])
        r = SimRobot(i, sp, rng_r.random() < cfg.selfish_frac, rng_r.randint(3, 10),
                     1.4 * (1 + 0.25 * (sp - 1)), 0.2, rng_r.uniform(0.6, 1.0) * 100.0)
        if core:
            r.client = ChargeClient(i, cfg, r.selfish)
        robots.append(r)

    inbox = defaultdict(list)
    msgs = Counter()          # "ctrl" - протокол charge, "tel" - телеметрия (не входит в стоимость)
    en = Counter()            # энергобаланс
    waits_c: dict[int, list[float]] = defaultdict(list)   # ожидания умерших в очереди

    def send(dst, rid, topic, payload, t):
        msgs["tel" if topic == "tel" else "ctrl"] += 1
        lost = rng_b.random() < p_loss          # всегда тянем число -> парность
        if not lost:
            inbox[t + 1].append((dst, rid, topic, payload))

    pending, all_tasks = [], []
    dockq: deque = deque()
    phys = None
    waits: dict[int, list[float]] = defaultdict(list)
    ontime = deaths = 0
    busy = 0
    starve = starve_booked = 0   # такты: слот физически пуст, а заявка есть
    dtimes = []                  # моменты смертей
    viol = Counter()
    dbg = {"viol_shown": False, "first_death": None}

    def release_tasks(r):
        if r.cur:
            pending.append(r.cur)
        pending.extend(r.queue)
        r.cur, r.queue = None, []

    def slack(r, t):
        rem, s = (r.left if r.cur else 0), None
        items = ([r.cur] if r.cur else []) + r.queue
        for k, tk in enumerate(items):
            rem += 0 if k == 0 and r.cur else math.ceil(tk["service"] / r.speed)
            v = tk["deadline"] - t - rem
            s = v if s is None else min(s, v)
        return s

    for t in range(T_end):
        # 1. доставка сообщений
        for dst, rid, topic, payload in inbox.pop(t, []):
            if dst == "arb":
                if topic == "tel":
                    core.observe(rid, t, payload["b"], payload["ch"])
                else:
                    for o in core.on_message(topic, rid, payload, t):
                        send("rob", o.rid, o.topic, o.payload, t)
            else:
                for tp, pl in robots[rid].client.on_message(topic, payload, t):
                    send("arb", rid, tp, pl, t)

        # 2. заказы
        if rng_t.random() < lam:
            sv = rng_t.randint(6, 14)
            tk = {"id": len(all_tasks), "service": sv, "deadline": t + sv + rng_t.randint(25, 60)}
            all_tasks.append(tk)
            pending.append(tk)

        # 3. диспетчер (EDF); упрощение: видит флаг accept напрямую
        pending.sort(key=lambda x: x["deadline"])
        rest = []
        for tk in pending:
            cands = [r for r in robots if r.mode == "work" and r.accept
                     and len(r.queue) + (1 if r.cur else 0) < Q_MAX]
            if not cands:
                rest.append(tk)
                continue
            b = min(cands, key=lambda r: (sum(math.ceil(x["service"] / r.speed) for x in r.queue)
                                          + (r.left if r.cur else 0), r.rid))
            b.queue.append(tk)
        pending = rest

        # 4. роботы
        for r in robots:
            if r.mode == "dead":
                continue
            if r.batt <= 0 and r.mode != "charging":
                if dbg["first_death"] is None:
                    dbg["first_death"] = t
                if debug:
                    cl = r.client      # состояния клиента: 0=IDLE 1=ASKING 2=GRANTED 3=CHARGING
                    print(f"[t={t}] DEATH rid={r.rid} selfish={r.selfish} v={r.speed} eta={r.eta} "
                          f"mode={r.mode} cl={cl.state if cl else None} "
                          f"paused={getattr(cl, 'paused', None)} "
                          f"waited={t - r.need_t if r.need_t is not None else None} done={r.done}")
                if r.need_t is not None:
                    waits_c[r.rid].append(t - r.need_t)      # учитываем ожидание умершего
                release_tasks(r)
                if r in dockq:
                    dockq.remove(r)
                r.mode, deaths = "dead", deaths + 1
                dtimes.append(t)
                continue

            v = RobotView(r.batt, r.cap, r.burn_w, r.eta, slack(r, t),
                          r.mode == "charging", burn_idle=r.burn_i,
                          burn_travel=r.burn_w * 0.7)
            if r.client:
                for tp, pl in r.client.step(t, v):
                    send("arb", r.rid, tp, pl, t)
                want = r.client.go_to_station
                r.accept = r.client.accept_tasks(v) and r.mode == "work"
                if r.client.paused and r.mode == "work":
                    release_tasks(r)            # ждущий робот сбрасывает очередь, стоит с расходом простоя
                if r.client.state == ChargeClient.ASKING and r.need_t is None:
                    r.need_t = t
                if r.mode == "dock_wait" and r.client.state == ChargeClient.IDLE:
                    dockq.remove(r)
                    r.mode, r.need_t = "work", None
            else:
                want = r.mode == "work" and r.batt / r.cap <= cfg.soc_request
                r.accept = r.mode == "work" and not want

            if r.mode == "work" and want:
                release_tasks(r)
                r.mode, r.left = "travel", r.eta
                if r.need_t is None:
                    r.need_t = t

            if r.mode == "travel":
                r.batt -= r.burn_w * 0.7
                en["travel"] += r.burn_w * 0.7
                r.left -= 1
                if r.left <= 0:
                    r.mode = "dock_wait"
                    dockq.append(r)
            elif r.mode == "dock_wait":
                r.batt -= r.burn_i
                en["wait"] += r.burn_i
            elif r.mode == "charging":
                if r.batt >= r.cap * cfg.soc_target:
                    en["hold"] += 1                   # слот занят уже зарядившимся роботом
                gain = min(r.cap, r.batt + cfg.charge_rate) - r.batt
                r.batt += gain
                en["charge"] += gain
                leave = False
                if r.client:
                    leave = r.client.state != ChargeClient.CHARGING
                elif r.batt >= r.cap * cfg.soc_target:
                    if r.selfish and r.hold < cfg.selfish_hold:
                        r.hold += 1
                    else:
                        leave = True
                if leave:
                    phys, r.mode, r.hold = None, "work", 0
            elif r.mode == "work":
                if r.cur is None and r.queue:
                    r.cur = r.queue.pop(0)
                    r.left = math.ceil(r.cur["service"] / r.speed)
                if r.cur:
                    r.batt -= r.burn_w
                    en["work"] += r.burn_w
                    r.left -= 1
                    if r.left <= 0:
                        r.done += 1
                        ontime += 1 if t <= r.cur["deadline"] else 0
                        r.cur = None
                else:
                    r.batt -= r.burn_i
                    en["idle"] += r.burn_i

        # физический вход в станцию (FIFO)
        if phys is None:
            while dockq:
                r = dockq.popleft()
                if r.mode == "dock_wait":
                    phys, r.mode = r, "charging"
                    if r.need_t is not None:
                        waits[r.rid].append(t - r.need_t)
                        r.need_t = None
                    break
        busy += 1 if phys is not None else 0
        if phys is None and any(x.need_t is not None and x.mode != "dead" for x in robots):
            starve += 1
            if core:
                s0 = core.slots[0]
                if s0.reserved_for is not None or s0.nxt is not None or s0.holder is not None:
                    starve_booked += 1    # арбитр считает слот занятым/забронированным

        # 5. телеметрия и арбитр
        if core:
            if t % 5 == 0:
                for r in robots:
                    if r.mode != "dead":
                        send("arb", r.rid, "tel", {"b": r.batt, "ch": r.mode == "charging"}, t)
            for o in core.tick(t):
                send("rob", o.rid, o.topic, o.payload, t)

            # инварианты R11-R14: счёт БЕЗУСЛОВНЫЙ (не зависит от debug)
            vs = core.invariant_violations(t)
            for vmsg in vs:
                viol[vmsg[:3]] += 1
            if debug and vs and not dbg["viol_shown"]:
                dbg["viol_shown"] = True
                print(f"[t={t}] FIRST VIOLATION:", vs)
                print("  claims:", {k: (c.t_req, c.t_seen, round(c.battery))
                                    for k, c in core.claims.items()})
                print("  robots:", [(x.rid, x.mode, x.client.state, x.client.paused,
                                     round(x.batt), x.selfish) for x in robots])
                s0 = core.slots[0]
                print("  slot:", dict(holder=s0.holder, reserved=s0.reserved_for,
                                      nxt=s0.nxt.rid if s0.nxt else None,
                                      lease_end=s0.lease_end, preempt_by=s0.preempt_by))
                print("  first_req:", dict(core.first_req))
                print("  trace:", getattr(core, "trace", [])[-6:])

    if debug:
        tr = getattr(core, "trace", []) if core else []
        first_pre = next((x[1] for x in tr if x[0] == "preempt"), None)
        print("SUMMARY first_death_t =", dbg["first_death"], "first_preempt_t =", first_pre,
              "preempts =", core.stats["preemptions"] if core else 0, "deaths =", deaths,
              "viol =", dict(viol))
        print("PREEMPT TRACE (type,t,holder,challenger,m_chal,m_hold,batt_hold,age):")
        for x in tr[:12]:
            print("  ", x)

    total = len(all_tasks)
    allw = [w for ws in waits.values() for w in ws]
    hw = [w for r in robots if not r.selfish for w in waits[r.rid]]
    sw = [w for r in robots if r.selfish for w in waits[r.rid]]
    mean = lambda xs: sum(xs) / len(xs) if xs else 0.0
    done = sum(r.done for r in robots)
    cens = [w for ws in waits_c.values() for w in ws]
    wait_mean_cens = mean(allw + cens)
    allw.sort()
    return {
        "policy": policy, "N": n, "lam": lam, "p": p_loss, "seed": seed,
        "tasks": total, "done": done,
        "miss_rate": 1 - ontime / total if total else 0.0,
        "deaths": deaths,
        "wait_mean": mean(allw), "wait_p95": allw[int(0.95 * (len(allw) - 1))] if allw else 0.0,
        "wait_max": max(allw) if allw else 0.0,
        "slot_util": busy / T_end,
        "starve_share": starve / T_end,
        "starve_booked_share": starve_booked / T_end,
        "dead_frac": sum(T_end - x for x in dtimes) / (n * T_end),
        "jain_tasks": jain(r.done for r in robots),
        "selfish_adv": (mean(hw) / mean(sw)) if sw and mean(sw) > 0 else 1.0,
        "selfish_adv_cens": _adv(robots, waits, waits_c),
        "wait_mean_cens": wait_mean_cens,
        "msgs_per_task": msgs["ctrl"] / max(done, 1),
        "sanctions": (core.stats["sanction_no_show"] + core.stats["sanction_overstay"]) if core else 0,
        "sanc_no_show": core.stats["sanction_no_show"] if core else 0,
        "sanc_overstay": core.stats["sanction_overstay"] if core else 0,
        "sanc_selfish_share": (sum(v for k, v in core.sanc_by_rid.items() if robots[k].selfish)
                               / max(sum(core.sanc_by_rid.values()), 1)) if core else 0.0,
        "preempts": core.stats["preemptions"] if core else 0,
        "false_claims": core.stats["false_claim"] if core else 0,
        "useful_rate": en["charge"] / T_end,          # полезная подача энергии (макс = charge_rate)
        "hold_share": en["hold"] / max(busy, 1),      # доля времени слота на удержание после зарядки
        "e_work": en["work"] / T_end, "e_idle": en["idle"] / T_end,
        "e_wait": en["wait"] / T_end, "e_travel": en["travel"] / T_end,
        "n_selfish": sum(r.selfish for r in robots), "n_fast": sum(r.speed == 2 for r in robots),
        "eta_mean": sum(r.eta for r in robots) / n,
        "viol_R11": viol["R11"], "viol_R12": viol["R12"],
        "viol_R13": viol["R13"], "viol_R14": viol["R14"],
    }