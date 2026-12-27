from __future__ import annotations

import re

from .inspector import SchemaInfo

_SAFE_ID = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _mermaid_entity(name: str) -> str:
    if _SAFE_ID.match(name):
        return name
    cleaned = re.sub(r"[^A-Za-z0-9_]", "_", name)
    if not cleaned or cleaned[0].isdigit():
        cleaned = f"t_{cleaned}"
    return cleaned


def _mermaid_type(col_type: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_]", "_", col_type.strip() or "ANY")
    return re.sub(r"_+", "_", cleaned).strip("_") or "ANY"


def _mermaid_attr(name: str) -> str:
    if _SAFE_ID.match(name):
        return name
    cleaned = re.sub(r"[^A-Za-z0-9_]", "_", name)
    if not cleaned or cleaned[0].isdigit():
        cleaned = f"c_{cleaned}"
    return cleaned


def render_mermaid(schema: SchemaInfo) -> str:
    lines: list[str] = ["erDiagram"]
    if not schema.tables:
        return "\n".join(lines)

    entity_map: dict[str, str] = {}
    used: set[str] = set()
    for table in schema.tables:
        base = _mermaid_entity(table.name)
        candidate = base
        counter = 2
        while candidate in used:
            candidate = f"{base}_{counter}"
            counter += 1
        entity_map[table.name] = candidate
        used.add(candidate)

    for table in schema.tables:
        entity = entity_map[table.name]
        pk_set = set(table.primary_key)
        fk_set = table.fk_column_names
        lines.append(f"    {entity} {{")
        for col in table.columns:
            col_type = _mermaid_type(col.col_type)
            attr_name = _mermaid_attr(col.name)
            markers: list[str] = []
            if col.name in pk_set:
                markers.append("PK")
            if col.name in fk_set:
                markers.append("FK")
            marker_str = f" {','.join(markers)}" if markers else ""
            lines.append(f"        {col_type} {attr_name}{marker_str}")
        lines.append("    }")

    for table in schema.tables:
        src = entity_map[table.name]
        for fk in table.foreign_keys:
            dst = entity_map.get(fk.to_table, _mermaid_entity(fk.to_table))
            label = ", ".join(fk.from_columns).replace('"', "'")
            lines.append(f'    {dst} ||--o{{ {src} : "{label}"')

    return "\n".join(lines)
