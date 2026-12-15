from __future__ import annotations

from ...core.types import Performative, Permission, Topic
from .base import AllocationMechanism


class ContractNet(AllocationMechanism):
    """Контрактная сеть: CFP всем роботам, затем ставки (PROPOSE/REFUSE), затем присуждение
    лучшему, остальным REJECT. Окно ожидания ставок задаёт cfg.cnp_bid_window."""
    name = "contract_net"

    # ------------------ сторона диспетчера (менеджер контракта) ------------------
    def dispatcher_on_task(self, d, task, now):
        cands = d.candidate_robots(task)
        if not cands:
            d.defer(task)
            return
        closes = now + d.env.cfg.cnp_bid_window
        d.mech_state.setdefault("calls", {})[task.task_id] = {
            "task": task, "invited": set(cands), "bids": {},
            "refused": set(), "closes_at": closes}
        for rid in cands:
            d.send(rid, Performative.CFP, Topic.TASK_CFP,
                   {"task": task, "reply_by": closes}, conv=task.task_id)

    def dispatcher_on_message(self, d, msg, now):
        if msg.topic != Topic.TASK_BID:
            return
        calls = d.mech_state.setdefault("calls", {})
        call = calls.get(msg.conversation_id)
        if call is None:      # торги уже закрыты, ставка опоздала
            if msg.performative == Performative.PROPOSE:
                d.send(msg.sender, Performative.REJECT_PROPOSAL, Topic.TASK_REJECT,
                       {"task_id": msg.conversation_id}, conv=msg.conversation_id)
            return
        if msg.performative == Performative.PROPOSE:
            call["bids"][msg.sender] = msg.content["finish"]
        else:
            call["refused"].add(msg.sender)
        if len(call["bids"]) + len(call["refused"]) >= len(call["invited"]):
            self._close(d, msg.conversation_id)

    def dispatcher_on_tick(self, d, now):
        for tid, call in list(d.mech_state.get("calls", {}).items()):
            if now >= call["closes_at"]:
                self._close(d, tid)

    def _close(self, d, tid):
        call = d.mech_state["calls"].pop(tid, None)
        if call is None:
            return
        bids = call["bids"]
        if not bids:
            d.defer(call["task"])
            return
        winner = min(bids, key=lambda r: (bids[r], r))
        d.assign(call["task"], winner, topic=Topic.TASK_AWARD,
                 performative=Performative.ACCEPT_PROPOSAL)
        for rid in bids:
            if rid != winner:
                d.send(rid, Performative.REJECT_PROPOSAL, Topic.TASK_REJECT,
                       {"task_id": tid}, conv=tid)

    # ------------------ сторона робота (участник) ------------------
    def robot_on_message(self, r, msg, now):
        if msg.topic == Topic.TASK_CFP:
            if not r.require(Permission.BID_FOR_TASK):
                return True
            task = msg.content["task"]
            finish = r.estimate_completion(task, now)
            if finish is None:
                r.send(msg.sender, Performative.REFUSE, Topic.TASK_BID,
                       {"task_id": task.task_id}, conv=task.task_id)
            else:
                r.send(msg.sender, Performative.PROPOSE, Topic.TASK_BID,
                       {"finish": finish}, conv=task.task_id)
            return True
        return msg.topic == Topic.TASK_REJECT   # проигрыш: ничего не делаем