from .core import ChargingArbiterCore
from .policy import make_policy
from .types import CHARGE_CHANNEL


class ChargerArbiter:            # ⚠️ наследуйте ваш базовый Agent
    name = "arbiter"

    def __init__(self, bus, cfg):
        self.bus, self.cfg = bus, cfg
        self.core = ChargingArbiterCore(make_policy(cfg.policy, cfg), cfg)

    def step(self, now):
        out = []
        for m in self.bus.receive(self.name):                  # ⚠️ ваш метод чтения inbox
            if m.channel == "telemetry":
                p = m.payload
                self.core.observe(m.sender_id, now, p["battery"], p.get("phase") == "CHARGING")
            elif m.channel == CHARGE_CHANNEL:
                out += self.core.on_message(m.topic, m.sender_id, m.payload, now)
        out += self.core.tick(now)
        for o in out:
            self.bus.send(CHARGE_CHANNEL, o.topic, self.name, f"robot_{o.rid}", o.payload)  # ⚠️