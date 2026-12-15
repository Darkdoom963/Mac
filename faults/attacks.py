"""ЛР4: диверсии (подделка, ложная срочность, отказ держателя) и защита подписью сообщений."""
from __future__ import annotations

import hashlib
import random

from ..agents.robot import Phase
from ..core.message import Message
from ..core.types import Performative, Topic
from .injectors import FaultInjector


class MessageAuth(FaultInjector):
    """ЗАЩИТА: подпись сообщений. Агенты подписывают исходящее (отправитель, получатель,
    топик, такт), перехватчик шины проверяет подпись и срезает её. Сообщение без
    верной подписи (подделка) отбрасывается. Ключ общий; содержимое подписью не
    покрывается (упрощение)."""
    name = "auth"

    def __init__(self, key: str = "lr4-shared-secret") -> None:
        self.key = key
        self.checked = 0
        self.rejected = 0
        self._tracer = None

    def _sig(self, sender, receiver, topic, t) -> str:
        raw = f"{self.key}|{sender}|{receiver}|{topic}|{t}"
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]

    def install(self, system) -> None:
        env = system.env
        self._tracer = env.tracer
        auth = self
        for agent in system.agents:
            def signed(to, performative, topic, content=None, conv=None,
                       _orig=agent.send, _aid=agent.id):
                c = dict(content or {})
                c["_sig"] = auth._sig(_aid, to, topic, env.now)
                return _orig(to, performative, topic, c, conv)
            agent.send = signed
        env.bus.interceptors.append(self._verify)

    def _verify(self, msg):
        self.checked += 1
        sig = msg.content.pop("_sig", None)
        if sig is not None and sig == self._sig(msg.sender, msg.receiver, msg.topic,
                                                msg.sent_at):
            return msg
        self.rejected += 1
        self._tracer.log("auth_reject", sender=msg.sender, receiver=msg.receiver,
                         topic=msg.topic)
        return None


class ForgedRelease(FaultInjector):
    """ДИВЕРСИЯ A: поддельный charge.release от имени робота, который сейчас заряжается,
    пока кто-то ждёт слот. Сообщение идёт напрямую через шину, в обход подписи."""
    name = "forged_release"

    def __init__(self, start: int = 100, period: int = 40, max_n: int = 12) -> None:
        self.start, self.period, self.max_n = start, period, max_n
        self.n = 0
        self._last = -10 ** 9

    def on_tick(self, system, now: int) -> None:
        if now < self.start or self.n >= self.max_n or now - self._last < self.period:
            return
        mgr = system.charger_manager
        core = getattr(mgr, "core", None)
        if core is None:
            return
        if not any(r.phase in (Phase.WAIT_CHARGE, Phase.TO_CHARGER)
                   for r in system.robots.values()):
            return
        for s in core.slots:
            if s.holder is None:
                continue
            rid = f"robot_{s.holder}"
            r = system.robots.get(rid)
            if r is None or r.phase != Phase.CHARGING:
                continue
            msg = Message(rid, mgr.id, Performative.INFORM, Topic.CHARGE_RELEASE,
                          {"station_id": mgr._slot_station[s.sid]})
            system.env.bus.send(msg, now)
            self.n += 1
            self._last = now
            system.env.tracer.log("attack", name="forged_release", victim=rid)
            return


class FalseUrgency(FaultInjector):
    """ДИВЕРСИЯ B: k честных роботов в каждой заявке указывают заряд fake_batt и срок 0
    (ложная срочность). Подмена на шине; телеметрия остаётся честной."""
    name = "false_urgency"

    def __init__(self, k: int = 3, fake_batt: float = 3.0) -> None:
        self.k, self.fake_batt = k, fake_batt
        self.attackers: list = []
        self.n = 0
        self._tracer = None

    def install(self, system) -> None:
        rng = random.Random(system.env.cfg.seed + 7)
        pool = [rid for rid, r in system.robots.items() if not getattr(r, "selfish", False)]
        self.attackers = sorted(rng.sample(pool, min(self.k, len(pool))))
        self._tracer = system.env.tracer
        system.env.bus.interceptors.append(self._icpt)

    def _icpt(self, msg):
        if msg.topic == Topic.CHARGE_REQUEST and msg.sender in self.attackers:
            msg.content["battery"] = self.fake_batt
            msg.content["slack"] = 0.0
            self.n += 1
            self._tracer.log("attack", name="false_urgency", robot=msg.sender)
        return msg


class HolderBreakdown(FaultInjector):
    """ДИВЕРСИЯ D: отказ робота прямо во время зарядки. В каждый из заданных тактов
    (или в первый после него, когда кто-то заряжается) ломается один заряжающийся робот."""
    name = "holder_breakdown"

    def __init__(self, times=(200, 500, 800, 1100)) -> None:
        self._todo = list(times)
        self.n = 0

    def on_tick(self, system, now: int) -> None:
        if not self._todo or now < self._todo[0]:
            return
        for rid, r in system.robots.items():
            if r.phase == Phase.CHARGING:
                r.break_down("injected_holder")
                self._todo.pop(0)
                self.n += 1
                system.env.tracer.log("attack", name="holder_breakdown", victim=rid)
                return