from __future__ import annotations

import textwrap
from typing import Dict, Tuple

import matplotlib
matplotlib.use("Agg")                       # без GUI: безопасно в PyCharm
import matplotlib.pyplot as plt
import networkx as nx


def _draw(edges: Dict[Tuple[str, str], str], node_labels: Dict[str, str],
          path: str, title: str, rad: float = 0.15) -> None:
    G = nx.DiGraph()
    G.add_nodes_from(node_labels)
    loops: Dict[str, str] = {}
    for (u, v), label in edges.items():
        if u == v:
            loops[u] = label
        else:
            G.add_edge(u, v)

    pos = nx.circular_layout(G)
    fig, ax = plt.subplots(figsize=(13, 10))
    nx.draw_networkx_nodes(G, pos, node_size=4200, node_color="#cfe8ff",
                           edgecolors="#333", ax=ax)
    nx.draw_networkx_labels(G, pos,
                            labels={k: textwrap.fill(v, 14) for k, v in node_labels.items()},
                            font_size=8, ax=ax)
    nx.draw_networkx_edges(G, pos, arrows=True, arrowsize=16, node_size=4200,
                           connectionstyle=f"arc3,rad={rad}", ax=ax)

    # подписи рёбер: середина дуги = середина отрезка + 0.5*rad*(dy, -dx)
    for (u, v), label in edges.items():
        if u == v:
            continue
        (x1, y1), (x2, y2) = pos[u], pos[v]
        dx, dy = x2 - x1, y2 - y1
        mx = (x1 + x2) / 2 + 0.5 * rad * dy
        my = (y1 + y2) / 2 - 0.5 * rad * dx
        ax.text(mx, my, textwrap.fill(label, 24), fontsize=7, ha="center", va="center",
                bbox=dict(boxstyle="round,pad=0.2", fc="white", ec="none", alpha=0.85))
    for u, label in loops.items():           # петли (робот-робот) подписываем над узлом
        x, y = pos[u]
        ax.text(x, y + 0.2, "петля: " + textwrap.fill(label, 24), fontsize=7, ha="center")

    ax.set_title(title)
    ax.axis("off")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def save_role_diagram(spec, path: str) -> None:
    """Диаграмма ролей: узлы = роли, рёбра = отношения."""
    edges: Dict[Tuple[str, str], str] = {}
    for rel in spec.relations:
        key = (rel.src.value, rel.dst.value)
        edges[key] = f"{edges[key]}; {rel.label}" if key in edges else rel.label
    _draw(edges, {r.role.value: r.title for r in spec.roles}, path, "Диаграмма ролей")


def save_channel_graph(spec, path: str) -> None:
    """Граф коммуникаций по каналам спецификации."""
    edges: Dict[Tuple[str, str], str] = {}
    for ch in spec.channels:
        key = (ch.src.value, ch.dst.value)
        label = f"{ch.name}: {', '.join(ch.topics)}" + ("" if ch.implemented else " (резерв)")
        edges[key] = f"{edges[key]}\n{label}" if key in edges else label
    _draw(edges, {r.role.value: r.title for r in spec.roles}, path,
          "Граф коммуникаций (каналы спецификации)")


def save_communication_graph(system, path: str) -> None:
    """Фактический граф коммуникаций по результатам прогона (число сообщений)."""
    stats = system.env.bus.stats
    edges = {pair: str(n) for pair, n in stats.by_pair.items()}
    nodes = {a.id: a.id for a in system.agents}
    _draw(edges, nodes, path, "Фактический граф коммуникаций (число сообщений)", rad=0.1)