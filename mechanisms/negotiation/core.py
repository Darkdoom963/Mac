from __future__ import annotations
import math
from collections import Counter, defaultdict
from typing import Optional

from .config import NegotiationConfig
from .policy import ConflictPolicy
from .reputation import ReputationBook
from .types import ChargeTopic as T, Claim, Out, Slot


class ChargingArbiterCore:
    """Чистая логика арбитра: без шины и времени, только (now, сообщения) -> [Out]."""

    def __init__(self, policy: ConflictPolicy, cfg: NegotiationConfig):
        self.policy, self.cfg = policy, cfg
        self.slots = [Slot(i) for i in range(cfg.n_slots)]
        self.claims: dict[int, Claim] = {}
        self.first_req: dict[int, int] = {}
        self.tel: dict[int, tuple[int, float]] = {}
        self.rep = ReputationBook(cfg)
        self.avg_service = cfg.default_service
        self.stats: Counter = Counter()
        self.wait_times: list[float] = []
        self.wait_by_rid: dict[int, list[float]] = defaultdict(list)
        self._pen_cd: dict[int, int] = {}
        self.sanc_by_rid: Counter = Counter()
        self.trace: list = []
        self._immune: dict[int, int] = {}

    # ---------------- вход ----------------
    def observe(self, rid: int, now: int, battery: float, charging: bool = False) -> None:
        self.tel[rid] = (now, battery)
        s = self._slot_of(rid)
        if charging and s is not None and s.reserved_for == rid:
            self._arrive(s, rid, now)

    def on_message(self, topic, rid: int, payload: dict, now: int) -> list[Out]:
        if topic == T.REQUEST:
            return self._on_request(rid, payload, now)
        if topic == T.ARRIVED:
            s = self._slot_of(rid)
            if s is not None and s.reserved_for == rid:
                self._arrive(s, rid, now)
            return []
        if topic == T.RELEASE:
            return self._on_release(rid, payload, now)
        return []

    # ---------------- тик ----------------
    def tick(self, now: int) -> list[Out]:
        out: list[Out] = []
        self._purge_dead(now)
        for s in self.slots:
            if s.reserved_for is not None and now > s.grant_deadline:
                rid = s.reserved_for
                self.stats["viol_no_show"] += 1
                self.first_req.pop(rid, None)
                out += self._sanction(rid, "no_show", now)
                out += self._release_slot(s, now)
            elif s.holder is not None and now > s.lease_end + (
                    0 if self.policy.sanctions else self.cfg.watchdog):
                rid = s.holder
                self.stats["viol_overstay"] += 1
                self.first_req.pop(rid, None)
                out += self._sanction(rid, "overstay", now, evict=True)
                out += self._release_slot(s, now)
            if s.nxt is not None and now > s.nxt_deadline:
                rid = s.nxt.rid
                self.stats["viol_no_show"] += 1
                self.first_req.pop(rid, None)
                out += self._sanction(rid, "no_show", now)
                s.nxt = None
        if self.policy.preemption:
            out += self._try_preempt(now)
        out += self._assign(now)
        self.rep.recover()
        self.stats["slot_busy_ticks"] += sum(1 for s in self.slots if s.holder is not None)
        if self.claims:
            self.stats["ticks_with_queue"] += 1
        return out

    # ---------------- живость (аналог R8) ----------------
    def _alive(self, rid: int, last_seen: int, now: int) -> bool:
        t = self.tel.get(rid, (None, 0.0))[0]
        last = last_seen if t is None else max(last_seen, t)
        return now - last <= self.cfg.alive_timeout

    def _purge_dead(self, now: int) -> None:
        for rid, c in list(self.claims.items()):
            if not self._alive(rid, c.t_seen, now):
                del self.claims[rid]
                self.first_req.pop(rid, None)
                self.stats["purged_dead"] += 1
        for s in self.slots:
            if s.nxt is not None and not self._alive(s.nxt.rid, s.nxt.t_seen, now):
                self.first_req.pop(s.nxt.rid, None)
                s.nxt = None
                self.stats["purged_dead"] += 1

    # ---------------- заявки ----------------
    def _on_request(self, rid, p, now) -> list[Out]:
        s = self._slot_of(rid)
        if s is not None:
            # идемпотентность: повтор grant, если слот/место в очереди уже закреплены за роботом
            mine = s.reserved_for == rid or (s.nxt is not None and s.nxt.rid == rid)
            return [self._grant_msg(rid, s)] if mine else []
        c = Claim(rid=rid, t_req=self.first_req.setdefault(rid, now), t_seen=now,
                  battery=p["battery"], cap=p["cap"], burn=p["burn"], eta=p["eta"],
                  need=p["need"], slack=p.get("slack"), tburn=p.get("tburn"),
                  vburn=p.get("vburn"))
        if self.policy.verify:
            self._verify(c, now)
        self.claims[rid] = c
        ranked = self._ranked(now)
        pos = [x.rid for x in ranked].index(rid)
        return [Out(rid, T.WAIT, {"pos": pos, "eta_wait": self._eta_wait(pos, now)})]

    def _verify(self, c: Claim, now: int) -> None:
        t, b = self.tel.get(c.rid, (None, None))
        if t is None or now - t > self.cfg.tel_fresh:
            return
        bu = c.burn if c.vburn is None else c.vburn
        est = max(b - bu * (now - t), 0.0)
        if c.battery < est - self.cfg.verify_tol * c.cap:
            if now - self._pen_cd.get(c.rid, -10**9) >= self.cfg.pen_cooldown:
                self.stats["false_claim"] += 1          # считаем факт обмана, а не каждый повтор
                self.rep.penalize(c.rid, self.cfg.pen_false_claim)
                self._pen_cd[c.rid] = now
            c.battery = est

    # ---------------- release ----------------
    def _on_release(self, rid, p, now) -> list[Out]:
        s = self._slot_of(rid)
        if s is None or s.holder != rid:
            return []              # дубликат/устаревший release: свежую заявку НЕ трогаем
        if not p.get("preempted"):
            if now <= s.lease_end:
                self.rep.reward(rid)
            self.first_req.pop(rid, None)
        return self._release_slot(s, now)

    def _release_slot(self, s: Slot, now: int) -> list[Out]:
        if s.holder is not None and s.charging_since:
            dur = now - s.charging_since
            if dur > 0:
                self.avg_service = 0.8 * self.avg_service + 0.2 * dur
        pb = s.preempt_by
        nx, nx_lease = s.nxt, s.nxt_lease
        s.reset()
        if pb is not None and pb in self.claims:
            return [self._reserve(s, self.claims[pb], now)]
        if nx is not None:                              # повышаем "следующего" до владельца брони
            s.reserved_for = nx.rid
            s.grant_deadline = now + self.cfg.arrive_grace
            s.lease_ticks = nx_lease
            s.holder_claim = nx
            s.busy_until = now + nx_lease
        return []

    # ---------------- выдача слота ----------------
    def _ranked(self, now: int) -> list[Claim]:
        return sorted(self.claims.values(),
                      key=lambda c: (-self.policy.score(c, now, self.rep.get(c.rid)), c.t_req, c.rid))

    def _assign(self, now: int) -> list[Out]:
        out = []
        for s in self.slots:
            ranked = self._ranked(now)
            if not ranked:
                break
            c = ranked[0]
            if s.is_free():
                out.append(self._reserve(s, c, now))
            elif (self.cfg.lookahead and s.holder is not None and s.reserved_for is None
                  and s.nxt is None and s.preempt_by is None):
                if self._remaining(s, now) <= math.ceil(c.eta):
                    out.append(self._pregrant(s, c, now))
        return out

    def _remaining(self, s: Slot, now: int) -> int:
        hc = s.holder_claim
        if hc is None:
            return 0
        return max(0, s.charging_since + math.ceil(hc.need / self.cfg.charge_rate) - now)

    def _note_grant(self, c: Claim, now: int) -> None:
        w = now - c.t_req
        self.wait_times.append(w)
        self.wait_by_rid[c.rid].append(w)
        self.stats["grants"] += 1

    def _reserve(self, s: Slot, c: Claim, now: int) -> Out:
        lease = math.ceil(c.need / self.cfg.charge_rate) + self.cfg.lease_margin
        s.reserved_for = c.rid
        s.grant_deadline = now + math.ceil(c.eta) + self.cfg.arrive_grace
        s.lease_ticks = lease
        s.holder_claim = c
        s.busy_until = now + math.ceil(c.eta) + lease
        self.claims.pop(c.rid, None)
        self._note_grant(c, now)
        return self._grant_msg(c.rid, s)

    def _pregrant(self, s: Slot, c: Claim, now: int) -> Out:
        lease = math.ceil(c.need / self.cfg.charge_rate) + self.cfg.lease_margin
        hold = max(math.ceil(c.eta), max(0, s.lease_end - now))
        extra = 0 if self.policy.sanctions else self.cfg.watchdog
        s.nxt, s.nxt_lease = c, lease
        s.nxt_deadline = now + hold + self.cfg.arrive_grace + extra
        self.claims.pop(c.rid, None)
        self._note_grant(c, now)
        self.stats["pregrants"] += 1
        return self._grant_msg(c.rid, s)

    def _arrive(self, s: Slot, rid: int, now: int) -> None:
        s.holder, s.reserved_for = rid, None
        s.charging_since = now
        s.lease_end = now + s.lease_ticks

    @staticmethod
    def _grant_msg(rid, s: Slot) -> Out:
        if s.nxt is not None and s.nxt.rid == rid:
            return Out(rid, T.GRANT, {"slot": s.sid, "lease": s.nxt_lease, "deadline": s.nxt_deadline})
        return Out(rid, T.GRANT, {"slot": s.sid, "lease": s.lease_ticks, "deadline": s.grant_deadline})

    # ---------------- вытеснение ----------------
    def _try_preempt(self, now: int) -> list[Out]:
        out: list[Out] = []
        k = self.cfg
        for s in self.slots:                     # повтор и добивание уже начатых вытеснений
            if s.holder is not None and s.preempt_by is not None:
                if now > s.preempt_deadline:
                    self.trace.append(("preempt_timeout", now, s.holder, s.preempt_by))
                    out += self._release_slot(s, now)
                elif now - s.last_preempt_msg >= 2:
                    s.last_preempt_msg = now
                    out.append(Out(s.holder, T.PREEMPT, {"by": s.preempt_by}))
        if any(s.is_free() for s in self.slots) or not self.claims:
            return out
        ranked = self._ranked(now)
        for s in self.slots:
            if (s.holder is None or s.holder_claim is None or s.preempt_by is not None
                    or s.nxt is not None or self._immune.get(s.holder, -1) > now):
                continue
            soc = self._est_battery(s, now) / max(s.holder_claim.cap, 1e-9)
            rem = self._remaining(s, now)
            for ch in ranked:
                if now - ch.t_seen > k.preempt_alive:      # призрак или устаревшая заявка
                    continue
                chm = ch.margin_at(now)
                if not self.policy.preempt_ok(chm, soc, rem, ch.eta):
                    continue
                victim = s.holder
                s.preempt_by = ch.rid
                s.preempt_deadline = now + k.preempt_grace
                s.last_preempt_msg = now
                self.stats["preemptions"] += 1
                self.first_req[victim] = now - k.preempt_credit   # кредит ограничен
                self._immune[victim] = self._immune[ch.rid] = now + k.preempt_immunity
                # (тип, t, держатель, претендент, запас претендента, SoC держателя, остаток, возраст)
                self.trace.append(("preempt", now, victim, ch.rid, round(chm, 1),
                                   round(soc, 2), rem, now - ch.t_req))
                out.append(Out(victim, T.PREEMPT, {"by": ch.rid}))
                return out
        return out

    def _est_battery(self, s: Slot, now: int) -> float:
        hc = s.holder_claim
        return min(hc.cap, hc.battery + self.cfg.charge_rate * (now - s.charging_since))

    # ---------------- санкции ----------------
    def _sanction(self, rid, kind, now, evict=False) -> list[Out]:
        if not self.policy.sanctions:
            return []
        pen = {"no_show": self.cfg.pen_no_show, "overstay": self.cfg.pen_overstay}[kind]
        self.rep.penalize(rid, pen)
        self.sanc_by_rid[rid] += 1
        self.stats["sanction_" + kind] += 1
        return [Out(rid, T.SANCTION, {"kind": kind, "evict": evict, "rep": self.rep.get(rid)})]

    # ---------------- вспомогательное ----------------
    def _slot_of(self, rid) -> Optional[Slot]:
        for s in self.slots:
            if s.holder == rid or s.reserved_for == rid or (s.nxt is not None and s.nxt.rid == rid):
                return s
        return None

    def _eta_wait(self, pos: int, now: int) -> float:
        rem = sorted(0 if s.is_free() else max(0, s.busy_until - now) for s in self.slots)
        return rem[0] + pos * self.avg_service / len(self.slots)

    def invariant_violations(self, now: int) -> list[str]:
        """R11-R14 для Monitor."""
        v = []
        used = [x for s in self.slots
                for x in (s.holder, s.reserved_for, s.nxt.rid if s.nxt else None) if x is not None]
        if len(used) != len(set(used)):
            v.append("R11: робот занимает более одного слота")
        for s in self.slots:
            if s.holder is not None and s.reserved_for is not None and s.holder == s.reserved_for:
                v.append("R11: слот одновременно holder и reserved для одного робота")
            lim = s.lease_end + (1 if self.policy.sanctions else self.cfg.watchdog + 1)
            if s.holder is not None and now > lim:
                v.append(f"R12: слот {s.sid} удерживается сверх аренды")
        for c in self.claims.values():
            if now - c.t_req > self.cfg.max_wait_bound:
                v.append(f"R13: робот {c.rid} ждёт > {self.cfg.max_wait_bound} тактов")
        for rid, r in self.rep.r.items():
            if not (self.cfg.rep_min - 1e-9 <= r <= 1.0 + 1e-9):
                v.append(f"R14: репутация {rid} вне границ")
        return v