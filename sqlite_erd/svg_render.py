from __future__ import annotations

from dataclasses import dataclass
from html import escape
import math

from .inspector import SchemaInfo, TableInfo

_BOX_WIDTH = 260
_HEADER_H = 34
_ROW_H = 22
_PAD_BOTTOM = 10
_GAP_X = 76
_GAP_Y = 54
_MARGIN = 40


@dataclass(frozen=True)
class _Box:
    table: TableInfo
    x: int
    y: int
    w: int
    h: int
    col_y: dict[str, float]


def _compute_layout(tables: tuple[TableInfo, ...]) -> tuple[dict[str, _Box], int, int]:
    if not tables:
        return {}, 520, 140

    cols = max(1, math.ceil(math.sqrt(len(tables))))
    rows = math.ceil(len(tables) / cols)

    row_heights = [0] * rows
    for idx, table in enumerate(tables):
        r = idx // cols
        h = _HEADER_H + max(1, len(table.columns)) * _ROW_H + _PAD_BOTTOM
        row_heights[r] = max(row_heights[r], h)

    boxes: dict[str, _Box] = {}
    y_cursor = _MARGIN
    for r in range(rows):
        for c in range(cols):
            idx = r * cols + c
            if idx >= len(tables):
                break
            table = tables[idx]
            x = _MARGIN + c * (_BOX_WIDTH + _GAP_X)
            h = _HEADER_H + max(1, len(table.columns)) * _ROW_H + _PAD_BOTTOM
            col_y: dict[str, float] = {}
            for ci, col in enumerate(table.columns):
                col_y[col.name] = y_cursor + _HEADER_H + ci * _ROW_H + _ROW_H / 2
            boxes[table.name] = _Box(
                table=table, x=x, y=y_cursor, w=_BOX_WIDTH, h=h, col_y=col_y
            )
        y_cursor += row_heights[r] + _GAP_Y

    total_w = _MARGIN * 2 + cols * _BOX_WIDTH + max(0, cols - 1) * _GAP_X
    total_h = max(180, y_cursor - _GAP_Y + _MARGIN)
    return boxes, total_w, total_h


def render_svg(schema: SchemaInfo, title: str | None = None) -> str:
    boxes, width, height = _compute_layout(schema.tables)
    top_offset = 36 if title else 0
    svg_h = height + top_offset

    parts: list[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {svg_h}" '
        f'width="{width}" height="{svg_h}" role="img">',
        "<defs>",
        '<marker id="fk-arrow" viewBox="0 0 10 10" refX="9" refY="5" '
        'markerWidth="7" markerHeight="7" orient="auto-start-reverse">',
        '<path d="M 0 1 L 10 5 L 0 9 z" fill="#475569"/>',
        "</marker>",
        "</defs>",
        f'<rect width="{width}" height="{svg_h}" fill="#f8fafc"/>',
    ]

    if title:
        parts.append(
            f'<text x="{_MARGIN}" y="28" font-family="ui-monospace, SFMono-Regular, monospace" '
            f'font-size="16" font-weight="700" fill="#0f172a">{escape(title)}</text>'
        )

    if not schema.tables:
        parts.append(
            f'<text x="{width // 2}" y="{svg_h // 2}" text-anchor="middle" '
            'font-family="ui-sans-serif, system-ui, sans-serif" font-size="14" '
            'fill="#64748b">No tables found in database</text>'
        )
        parts.append("</svg>")
        return "\n".join(parts)

    parts.append(f'<g transform="translate(0,{top_offset})">')

    for table in schema.tables:
        src_box = boxes[table.name]
        for fk in table.foreign_keys:
            dst_box = boxes.get(fk.to_table)
            if dst_box is None:
                continue
            src_col = fk.from_columns[0]
            dst_col = fk.to_columns[0] if fk.to_columns else ""
            sy = src_box.col_y.get(src_col, src_box.y + _HEADER_H / 2)
            dy = dst_box.col_y.get(dst_col, dst_box.y + _HEADER_H / 2)

            if table.name == fk.to_table:
                sx = src_box.x + src_box.w
                loop_x = sx + 34
                d = (
                    f"M {sx:.1f} {sy:.1f} "
                    f"C {loop_x:.1f} {sy:.1f}, {loop_x:.1f} {dy:.1f}, {sx:.1f} {dy:.1f}"
                )
            elif src_box.x < dst_box.x:
                sx = src_box.x + src_box.w
                dx = dst_box.x
                mx = (sx + dx) / 2
                d = f"M {sx:.1f} {sy:.1f} C {mx:.1f} {sy:.1f}, {mx:.1f} {dy:.1f}, {dx:.1f} {dy:.1f}"
            elif src_box.x > dst_box.x:
                sx = src_box.x
                dx = dst_box.x + dst_box.w
                mx = (sx + dx) / 2
                d = f"M {sx:.1f} {sy:.1f} C {mx:.1f} {sy:.1f}, {mx:.1f} {dy:.1f}, {dx:.1f} {dy:.1f}"
            else:
                sx = src_box.x + src_box.w
                dx = dst_box.x + dst_box.w
                curve_x = sx + 30
                d = f"M {sx:.1f} {sy:.1f} C {curve_x:.1f} {sy:.1f}, {curve_x:.1f} {dy:.1f}, {dx:.1f} {dy:.1f}"

            parts.append(
                f'<path d="{d}" fill="none" stroke="#64748b" stroke-width="1.5" '
                'marker-end="url(#fk-arrow)"/>'
            )

    for table in schema.tables:
        box = boxes[table.name]
        pk_set = set(table.primary_key)
        fk_set = table.fk_column_names
        parts.append(
            f'<rect x="{box.x}" y="{box.y}" width="{box.w}" height="{box.h}" '
            'rx="6" fill="#ffffff" stroke="#cbd5e1" stroke-width="1.5"/>'
        )
        parts.append(
            f'<rect x="{box.x}" y="{box.y}" width="{box.w}" height="{_HEADER_H}" '
            'rx="6" fill="#0f172a"/>'
        )
        parts.append(
            f'<rect x="{box.x}" y="{box.y + _HEADER_H - 6}" width="{box.w}" height="6" '
            'fill="#0f172a"/>'
        )
        label = table.name if len(table.name) <= 28 else table.name[:25] + "..."
        parts.append(
            f'<text x="{box.x + 12}" y="{box.y + 22}" '
            'font-family="ui-monospace, SFMono-Regular, monospace" font-size="13" '
            f'font-weight="700" fill="#f8fafc">{escape(label)}</text>'
        )

        if not table.columns:
            parts.append(
                f'<text x="{box.x + 12}" y="{box.y + _HEADER_H + 16}" '
                'font-family="ui-sans-serif, system-ui, sans-serif" font-size="11" '
                'fill="#94a3b8">(no columns)</text>'
            )
            continue

        for ci, col in enumerate(table.columns):
            cy = box.y + _HEADER_H + ci * _ROW_H + 15
            badge = ""
            badge_color = "#64748b"
            if col.name in pk_set and col.name in fk_set:
                badge = "PFK"
                badge_color = "#7c3aed"
            elif col.name in pk_set:
                badge = "PK"
                badge_color = "#b45309"
            elif col.name in fk_set:
                badge = "FK"
                badge_color = "#0369a1"

            if badge:
                parts.append(
                    f'<text x="{box.x + 10}" y="{cy}" '
                    'font-family="ui-monospace, SFMono-Regular, monospace" font-size="10" '
                    f'font-weight="700" fill="{badge_color}">{badge}</text>'
                )

            col_label = col.name if len(col.name) <= 20 else col.name[:17] + "..."
            parts.append(
                f'<text x="{box.x + 38}" y="{cy}" '
                'font-family="ui-monospace, SFMono-Regular, monospace" font-size="11" '
                f'fill="#1e293b">{escape(col_label)}</text>'
            )
            type_label = (col.col_type or "ANY")[:12]
            parts.append(
                f'<text x="{box.x + box.w - 10}" y="{cy}" text-anchor="end" '
                'font-family="ui-monospace, SFMono-Regular, monospace" font-size="10" '
                f'fill="#64748b">{escape(type_label)}</text>'
            )

    parts.append("</g>")
    parts.append("</svg>")
    return "\n".join(parts)
