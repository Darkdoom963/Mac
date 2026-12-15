from __future__ import annotations

import json
from dataclasses import dataclass, field, fields, asdict
from typing import List


@dataclass
class ScenarioConfig:
    # --- общее
    seed: int = 42
    max_ticks: int = 800
    # --- мир
    width: int = 20
    height: int = 20
    n_chargers: int = 1
    charger_capacity: int = 2
    # --- заявки
    n_tasks: int = 30
    arrival_rate: float = 0.5        # вероятность появления заявки в тик
    deadline_base: int = 10
    deadline_slack: float = 2.0
    max_task_weight: float = 3.5
    # --- роботы
    n_robots: int = 5
    robot_speeds: List[int] = field(default_factory=lambda: [1, 2])
    robot_capacity: float = 5.0      # номинал; фактически умножается на U(0.7, 1.3)
    max_queue: int = 3
    consume_per_cell: float = 0.5
    charge_rate: float = 5.0
    charge_target: float = 95.0
    low_battery: float = 25.0
    battery_reserve: float = 16.0
    idle_consume: float = 0.0           # расход заряда за такт вне движения (ЛР3); 0 = как в ЛР1-2
    charge_retry_ticks: int = 20
    heartbeat_period: int = 5
    liveness_factor: int = 3         # отказ = нет heartbeat дольше period * factor
    # --- менеджер зарядки
    lease_ticks: int = 80
    # --- связь
    latency: int = 1                 # >= 1
    loss_prob: float = 0.0
    # --- механизмы (подставляются по имени)
    allocation: str = "centralized"
    conflict_policy: str = "fcfs"
    retry_period: int = 5
    cnp_bid_window: int = 4
    auction_invited: int = 3        # сколько роботов приглашает аукцион
    assign_ack: bool = False        # сверка назначений по heartbeat с повтором
    ack_grace: int = 12             # тиков до первого сомнения; >= 2*period + 2*latency
    order_ack: bool = False      # заказчик повторяет task.new до task.received
    task_cancel: bool = False       # отмена дублей: диспетчер снимает задачу с лишних держателей
    order_retry: int = 8         # через сколько тиков повторять (>= 2*latency + 2)
    order_max_tries: int = 8     # максимум отправок одной заявки
    # веса стоимости координации C = a*msg/задачу + b*задержка + g*повторы/задачу
    cost_alpha: float = 1.0
    cost_beta: float = 1.0
    cost_gamma: float = 3.0

    @classmethod
    def from_json(cls, path: str) -> "ScenarioConfig":
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        unknown = set(data) - {fld.name for fld in fields(cls)}
        if unknown:
            raise ValueError(f"Неизвестные параметры сценария: {unknown}")
        return cls(**data)

    def to_dict(self) -> dict:
        return asdict(self)