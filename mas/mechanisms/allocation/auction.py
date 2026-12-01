from __future__ import annotations

from ...core.types import Performative, Topic
from .contract_net import ContractNet


class SealedBidAuction(ContractNet):
    """Аукцион с закрытыми ставками (один раунд).

    От контрактной сети отличается двумя вещами:
    1) приглашаются не все, а K лучших роботов по оценке диспетчера
       (cfg.auction_invited), оценка берётся из убеждений (heartbeat);
    2) проигравшим REJECT не рассылается: они о результате не уведомляются.
    Сторона робота (ставка по CFP) и обработка ставок наследуются.
    """
    name = "auction"

    def dispatcher_on_task(self, d, task, now):
        ranked = []
        for rid in d.candidate_robots(task):
            f = d.estimate_finish(rid, task, now)
            if f is not None:
                ranked.append((f, rid))
        ranked.sort()
        invited = [rid for _, rid in ranked[: d.env.cfg.auction_invited]]
        if not invited:
            d.defer(task)
            return
        closes = now + d.env.cfg.cnp_bid_window
        d.mech_state.setdefault("calls", {})[task.task_id] = {
            "task": task, "invited": set(invited), "bids": {},
            "refused": set(), "closes_at": closes}
        for rid in invited:
            d.send(rid, Performative.CFP, Topic.TASK_CFP,
                   {"task": task, "reply_by": closes},
                   conv=task.task_id)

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
        # проигравшим уведомления не отправляются