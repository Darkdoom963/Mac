"""Ограничения R11-R14 для монитора: срабатывают на аудит-событии neg_invariant арбитра.

Регистрируются в реестре монитора конкретной системы (DEFAULT_CONSTRAINTS ЛР2 не трогаем).
Событие приходит по шине: при loss_prob > 0 часть событий теряется.
"""
from __future__ import annotations

NEG_CODES = ("R11", "R12", "R13", "R14")
_TEXT = {
    "R11": "слот выдан более чем одному роботу",
    "R12": "удержание слота дольше аренды",
    "R13": "ожидание зарядки дольше max_wait_bound",
    "R14": "репутация вне [rep_min, 1]",
}


def _make(code):
    def check(ev):
        if ev.get("event") == "neg_invariant" and code in (ev.get("codes") or ()):
            return f"{code}: {_TEXT[code]} (t={ev.get('t')}, n={ev.get('n')})"
        return None
    return check


NEG_CONSTRAINTS = {c: _make(c) for c in NEG_CODES}


def install_neg_constraints(system) -> None:
    system.monitor.constraints.update(NEG_CONSTRAINTS)