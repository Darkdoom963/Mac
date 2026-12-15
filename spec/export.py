from __future__ import annotations

from .model import MASSpec


def roles_mermaid(spec: MASSpec) -> str:
    """Диаграмма ролей: узлы = роли, рёбра = отношения между ролями."""
    lines = ["flowchart LR"]
    for r in spec.roles:
        lines.append(f'    {r.role.name}["{r.title}"]')
    for rel in spec.relations:
        lines.append(f'    {rel.src.name} -- "{rel.label}" --> {rel.dst.name}')
    return "\n".join(lines)


def comm_mermaid(spec: MASSpec) -> str:
    """Граф коммуникаций: рёбра = каналы с перечнем тем; пунктир = канал в резерве."""
    lines = ["flowchart LR"]
    for r in spec.roles:
        lines.append(f'    {r.role.name}["{r.title}"]')
    for ch in spec.channels:
        arrow = "-->" if ch.implemented else "-.->"
        topics = ", ".join(ch.topics)
        lines.append(f'    {ch.src.name} {arrow}|"{ch.name}: {topics}"| {ch.dst.name}')
    return "\n".join(lines)


def to_markdown(spec: MASSpec) -> str:
    """Полное текстовое описание спецификации (основа раздела отчёта)."""
    out = [f"# {spec.name}", "", spec.description, "", "## 1. Роли агентов", ""]

    for r in spec.roles:
        out += [f"### {r.title} (`{r.role.value}`)", "",
                f"*{r.description}*  ", f"Кратность: {r.cardinality}", ""]
        sections = (("Цели", r.goals), ("Знания", r.knowledge), ("Состояния", r.states),
                    ("Действия", r.actions), ("Средства", r.tools))
        for label, items in sections:
            if items:
                out.append(f"**{label}:**")
                out += [f"- {item}" for item in items]
                out.append("")
        out += ["**Полномочия:** " + ", ".join(sorted(p.value for p in r.permissions)), ""]

    out += ["## 2. Средства (инструменты)", "",
            "| Средство | Описание | Используют | Режимы отказа |",
            "|---|---|---|---|"]
    for t in spec.tools:
        users = ", ".join(x.value for x in t.used_by) or "—"
        modes = "; ".join(t.failure_modes) or "—"
        out.append(f"| {t.name} | {t.description} | {users} | {modes} |")

    out += ["", "## 3. Ресурсы и источники конфликтов", "",
            "| Ресурс | Описание | Конкуренты | Конфликт |",
            "|---|---|---|---|"]
    for res in spec.resources:
        who = ", ".join(x.value for x in res.contenders)
        out.append(f"| {res.name} | {res.description} | {who} | {res.conflict} |")

    out += ["", "## 4. Каналы связи", "",
            "| Канал | От | Кому | Темы | Статус |",
            "|---|---|---|---|---|"]
    for c in spec.channels:
        status = "реализован" if c.implemented else "резерв (ЛР2-4)"
        out.append(f"| {c.name} | {c.src.value} | {c.dst.value} | "
                   f"{', '.join(c.topics)} | {status} |")

    out += ["", "## 5. Правила взаимодействия", ""]
    out += [f"- **{rule.rule_id}.** {rule.text}" for rule in spec.rules]

    out += ["", "## 6. Точки расширения для следующих работ", "",
            "| ЛР | Интерфейс | Где | Описание |",
            "|---|---|---|---|"]
    for e in spec.extension_points:
        out.append(f"| {e.lab} | {e.name} | `{e.where}` | {e.description} |")

    out += ["", "## 7. Диаграмма ролей", "", "```mermaid", roles_mermaid(spec), "```", "",
            "## 8. Граф коммуникаций (по каналам)", "", "```mermaid",
            comm_mermaid(spec), "```", ""]
    return "\n".join(out)