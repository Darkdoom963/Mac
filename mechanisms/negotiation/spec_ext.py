"""Спецификация МАС для ЛР3: канал charge расширен, WAREHOUSE_SPEC (ЛР1-2) не изменяется."""
from __future__ import annotations

from dataclasses import replace

from ...core.types import Role as R, Topic as T
from ...spec import WAREHOUSE_SPEC
from ...spec.model import ChannelSpec, RuleSpec

# робот -> арбитр: request, arrived, release + телеметрия для проверки заявок
CHARGE_REQ_TOPICS = (T.CHARGE_REQUEST, T.CHARGE_ARRIVED, T.CHARGE_RELEASE, T.ROBOT_STATE)
# арбитр -> робот: grant, wait, preempt, sanction (+ revoke: окончание аренды, как в ЛР2)
CHARGE_RESP_TOPICS = (T.CHARGE_GRANT, T.CHARGE_WAIT, T.CHARGE_PREEMPT,
                      T.CHARGE_SANCTION, T.CHARGE_REVOKE)

NEG_CHANNELS = tuple(c for c in WAREHOUSE_SPEC.channels
                     if c.name not in ("charge_req", "charge_resp")) + (
    ChannelSpec("charge_req", R.ROBOT, R.CHARGER_MANAGER, CHARGE_REQ_TOPICS,
                "Канал charge: запрос, прибытие, освобождение, телеметрия"),
    ChannelSpec("charge_resp", R.CHARGER_MANAGER, R.ROBOT, CHARGE_RESP_TOPICS,
                "Канал charge: выдача, ожидание, вытеснение, санкции"),
)

NEG_RULES = WAREHOUSE_SPEC.rules + (
    RuleSpec("R11", "Слот зарядки в любой момент занят не более чем charger_capacity роботами "
                    "(при ёмкости 1: не двумя)."),
    RuleSpec("R12", "Удержание слота не превышает срока аренды с допуском на срабатывание "
                    "сторожевого таймера."),
    RuleSpec("R13", "Ожидание слота не превышает max_wait_bound тактов."),
    RuleSpec("R14", "Репутация каждого робота лежит в [rep_min, 1]."),
)

NEG_SPEC = replace(WAREHOUSE_SPEC,
                   name=WAREHOUSE_SPEC.name + " (ЛР3: переговоры за слот зарядки)",
                   channels=NEG_CHANNELS, rules=NEG_RULES)

assert not NEG_SPEC.validate(), NEG_SPEC.validate()