from __future__ import annotations

from typing import Any, Dict, List, Optional

from ..core.agent import BaseAgent
from ..core.types import Performative, Permission, Role, Topic
from ..domain.geometry import manhattan


class ChargerManager(BaseAgent):
    role = Role.CHARGER_MANAGER

    def __init__(self, agent_id, env, monitor_id: Optional[str] = None) -> None:
        super().__init__(agent_id, env)
        self.monitor_id = monitor_id
        self.stations = {s.station_id: s for s in env.world.stations}
        # station_id -> {robot_id: тик окончания аренды}
        self.occupancy: Dict[str, Dict[str, int]] = {sid: {} for sid in self.stations}
        self.queue: List[Dict[str, Any]] = []
        self.wait_times: List[int] = []

    def _holder_station(self, robot: str) -> Optional[str]:
        for sid, occ in self.occupancy.items():
            if robot in occ:
                return sid
        return None

    # ============================ сообщения ============================
    def on_message(self, msg) -> None:
        now = self.env.now
        if msg.topic == Topic.CHARGE_REQUEST:
            self._enqueue(msg, now)
        elif msg.topic == Topic.CHARGE_RELEASE:
            sid = self._holder_station(msg.sender)
            if sid is not None:
                del self.occupancy[sid][msg.sender]

    def _enqueue(self, msg, now: int) -> None:
        sid = self._holder_station(msg.sender)
        if sid is not None:                  # слот уже выдан (grant мог потеряться): повторить
            self._send_grant(msg.sender, sid)
            return
        for req in self.queue:
            if req["robot"] == msg.sender:   # повторный запрос: обновить данные, место сохранить
                req.update(battery=msg.content["battery"], pos=tuple(msg.content["pos"]))
                return
        self.queue.append({"robot": msg.sender, "t_req": now,
                           "pos": tuple(msg.content["pos"]),
                           "battery": msg.content["battery"],
                           "queue_len": msg.content["queue_len"]})

    # ============================== такты ==============================
    def act(self, now: int) -> None:
        for sid, occ in self.occupancy.items():          # истечение аренды (R5)
            for robot, end in list(occ.items()):
                if now >= end:
                    del occ[robot]
                    self.send(robot, Performative.INFORM, Topic.CHARGE_REVOKE,
                              {"station_id": sid})
                    self.audit("lease_expired", robot=robot, station=sid)
        self._grant(now)

    def _free_slots(self) -> int:
        return sum(s.capacity - len(self.occupancy[sid])
                   for sid, s in self.stations.items())

    def _grant(self, now: int) -> None:
        if not self.queue or self._free_slots() <= 0:
            return
        if not self.require(Permission.ALLOCATE_RESOURCE):
            return
        # конфликт за слоты разрешает подключаемая политика (ЛР3)
        chosen = self.env.conflict_policy.select(list(self.queue), self._free_slots(), now)
        for req in chosen:
            free = [sid for sid, s in self.stations.items()
                    if len(self.occupancy[sid]) < s.capacity]
            if not free:
                break
            sid = min(free, key=lambda x: manhattan(self.stations[x].pos, req["pos"]))
            self.occupancy[sid][req["robot"]] = now + self.env.cfg.lease_ticks
            self.queue.remove(req)
            self.wait_times.append(now - req["t_req"])
            self._send_grant(req["robot"], sid)
            self.audit("charge_grant", robot=req["robot"], station=sid,
                       occupancy=len(self.occupancy[sid]),
                       capacity=self.stations[sid].capacity)

    def _send_grant(self, robot: str, sid: str) -> None:
        self.send(robot, Performative.INFORM, Topic.CHARGE_GRANT,
                  {"station_id": sid, "pos": self.stations[sid].pos})