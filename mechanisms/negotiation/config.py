from __future__ import annotations
from dataclasses import dataclass


@dataclass(frozen=True)
class NegotiationConfig:
    policy: str = "none"          # none|fcfs|priority|full|full-norep|full-nopreempt|full-noverify
    n_slots: int = 1
    charge_rate: float = 4.0      # энергии/такт
    soc_request: float = 0.45     # порог подачи заявки
    soc_target: float = 0.80
    safe_margin: float = 6.0      # тактов: ниже - робот не берёт новые задачи
    req_retry: int = 6
    lease_margin: int = 4
    arrive_grace: int = 12
    watchdog: int = 40            # страховка для политик без санкций
    default_service: float = 12.0
    # срочность / приоритет
    t_batt: float = 25.0
    t_dead: float = 25.0
    w_batt: float = 1.0
    w_dead: float = 0.8
    w_age: float = 0.02
    # вытеснение
    preempt_margin: float = 5.0
    preempt_hold_margin: float = 20.0
    preempt_grace: int = 4
    # репутация и санкции
    rep_min: float = 0.2
    rep_recover: float = 0.002
    rep_reward: float = 0.02
    pen_no_show: float = 0.10
    pen_overstay: float = 0.20
    pen_false_claim: float = 0.25
    pen_cooldown: int = 20
    verify_tol: float = 0.10      # доля ёмкости
    tel_fresh: int = 12
    # эгоистичные агенты
    selfish_frac: float = 0.25
    selfish_understate: float = 0.5
    selfish_hold: int = 15
    # R13
    max_wait_bound: int = 400
    lookahead: bool = True        # предварительная выдача следующему, пока текущий заряжается
    alive_timeout: int = 25
    preempt_floor: float = 3.0  # претендент должен успеть дожить до освобождения слота
    preempt_hold_soc: float = 0.5  # держатель вытесняется только если заряжен >= 50%
    preempt_alive: int = 12  # заявка претендента не старше (отсекает "призраков")
    preempt_immunity: int = 150  # иммунитет участников вытеснения (против пинг-понга)
    preempt_credit: int = 30  # кредит ожидания вытесненного ограничен
    # тактов без заявки/телеметрии -> робот считается мёртвым (как R8)