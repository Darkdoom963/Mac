"""Генерация материалов для отчёта ЛР1 в docs/generated/."""
from pathlib import Path

from mas.config import ScenarioConfig
from mas.sim.simulation import Simulation
from mas.spec import WAREHOUSE_SPEC
from mas.spec.export import comm_mermaid, roles_mermaid, to_markdown
from mas.viz.diagrams import (save_channel_graph, save_communication_graph,
                              save_role_diagram)

out = Path("docs/generated")
out.mkdir(parents=True, exist_ok=True)

(out / "specification.md").write_text(to_markdown(WAREHOUSE_SPEC), encoding="utf-8")
(out / "roles.mmd").write_text(roles_mermaid(WAREHOUSE_SPEC), encoding="utf-8")
(out / "communications.mmd").write_text(comm_mermaid(WAREHOUSE_SPEC), encoding="utf-8")
save_role_diagram(WAREHOUSE_SPEC, str(out / "roles.png"))
save_channel_graph(WAREHOUSE_SPEC, str(out / "channels.png"))

# фактические графы коммуникаций для обоих механизмов распределения
for alloc in ("centralized", "contract_net"):
    sim = Simulation(ScenarioConfig(n_tasks=20, n_robots=4, allocation=alloc))
    sim.run()
    save_communication_graph(sim.system, str(out / f"comm_run_{alloc}.png"))

print("Готово:", out.resolve())