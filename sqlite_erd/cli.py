from __future__ import annotations

import argparse
from dataclasses import asdict
from html import escape
import json
from pathlib import Path
import sys
from typing import Sequence

from .auditor import AuditFinding, audit_schema
from .inspector import SchemaInfo, inspect_database
from .mermaid import render_mermaid
from .svg_render import render_svg


def render_markdown(
    schema: SchemaInfo,
    findings: Sequence[AuditFinding],
    title: str | None = None,
) -> str:
    heading = title or f"Schema Report: {schema.source}"
    lines: list[str] = [
        f"# {heading}",
        "",
        f"- Tables: {len(schema.tables)}",
        f"- Views: {len(schema.views)}",
        f"- Triggers: {len(schema.triggers)}",
        f"- Audit findings: {len(findings)}",
        "",
        "## ER Diagram",
        "",
        "```mermaid",
        render_mermaid(schema),
        "```",
        "",
        "## Audit Findings",
        "",
    ]

    if not findings:
        lines.append("No structural issues detected.")
    else:
        lines.append("| Severity | Rule | Table | Message |")
        lines.append("| --- | --- | --- | --- |")
        for f in findings:
            msg = f.message.replace("|", "\\|")
            tbl = f.table.replace("|", "\\|")
            lines.append(f"| {f.severity} | `{f.rule}` | `{tbl}` | {msg} |")

    lines.extend(["", "## Tables", ""])
    if not schema.tables:
        lines.append("No tables present.")
    for table in schema.tables:
        count_suffix = f" ({table.row_count} rows)" if table.row_count is not None else ""
        lines.append(f"### `{table.name}`{count_suffix}")
        lines.append("")
        lines.append("| Column | Type | Not Null | Default | Key |")
        lines.append("| --- | --- | --- | --- | --- |")
        pk_set = set(table.primary_key)
        fk_set = table.fk_column_names
        for col in table.columns:
            keys = []
            if col.name in pk_set:
                keys.append("PK")
            if col.name in fk_set:
                keys.append("FK")
            default = "" if col.default_value is None else str(col.default_value)
            lines.append(
                f"| `{col.name}` | `{col.col_type or 'ANY'}` | "
                f"{'YES' if col.notnull else 'NO'} | `{default}` | {','.join(keys)} |"
            )
        if table.indexes:
            lines.append("")
            lines.append("Indexes:")
            for idx in table.indexes:
                flag = "UNIQUE " if idx.unique else ""
                cols = ", ".join(idx.columns)
                lines.append(f"- {flag}`{idx.name}` ({cols})")
        lines.append("")

    if schema.views:
        lines.extend(["## Views", ""])
        for view in schema.views:
            lines.append(f"- `{view.name}`")
        lines.append("")

    if schema.triggers:
        lines.extend(["## Triggers", ""])
        for trigger in schema.triggers:
            lines.append(f"- `{trigger.name}` on `{trigger.table_name}`")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def render_html(
    schema: SchemaInfo,
    findings: Sequence[AuditFinding],
    title: str | None = None,
) -> str:
    heading = escape(title or f"Schema Report: {schema.source}")
    svg = render_svg(schema, title=None)

    finding_rows = []
    for f in findings:
        sev = escape(f.severity)
        finding_rows.append(
            f'<tr class="sev-{sev}">'
            f"<td>{sev}</td>"
            f"<td><code>{escape(f.rule)}</code></td>"
            f"<td><code>{escape(f.table)}</code></td>"
            f"<td>{escape(f.message)}</td>"
            "</tr>"
        )
    audit_section = (
        '<p class="muted">No structural issues detected.</p>'
        if not finding_rows
        else (
            "<table><thead><tr><th>Severity</th><th>Rule</th><th>Table</th>"
            "<th>Message</th></tr></thead><tbody>"
            + "".join(finding_rows)
            + "</tbody></table>"
        )
    )

    table_sections = []
    for table in schema.tables:
        pk_set = set(table.primary_key)
        fk_set = table.fk_column_names
        count_html = (
            f' <span class="muted">({table.row_count} rows)</span>'
            if table.row_count is not None
            else ""
        )
        col_rows = []
        for col in table.columns:
            keys = []
            if col.name in pk_set:
                keys.append("PK")
            if col.name in fk_set:
                keys.append("FK")
            default = "" if col.default_value is None else str(col.default_value)
            col_rows.append(
                "<tr>"
                f"<td><code>{escape(col.name)}</code></td>"
                f"<td>{escape(col.col_type or 'ANY')}</td>"
                f"<td>{'YES' if col.notnull else 'NO'}</td>"
                f"<td><code>{escape(default)}</code></td>"
                f"<td>{escape(', '.join(keys))}</td>"
                "</tr>"
            )
        idx_html = ""
        if table.indexes:
            items = "".join(
                f"<li>{'UNIQUE ' if idx.unique else ''}<code>{escape(idx.name)}</code> "
                f"({escape(', '.join(idx.columns))})</li>"
                for idx in table.indexes
            )
            idx_html = f"<h4>Indexes</h4><ul>{items}</ul>"
        table_sections.append(
            f"<section class=\"card\"><h3><code>{escape(table.name)}</code>{count_html}</h3>"
            "<table><thead><tr><th>Column</th><th>Type</th><th>Not Null</th>"
            "<th>Default</th><th>Key</th></tr></thead><tbody>"
            + "".join(col_rows)
            + f"</tbody></table>{idx_html}</section>"
        )

    views_html = ""
    if schema.views:
        items = "".join(f"<li><code>{escape(v.name)}</code></li>" for v in schema.views)
        views_html = f"<section class=\"card\"><h2>Views</h2><ul>{items}</ul></section>"

    triggers_html = ""
    if schema.triggers:
        items = "".join(
            f"<li><code>{escape(t.name)}</code> on <code>{escape(t.table_name)}</code></li>"
            for t in schema.triggers
        )
        triggers_html = f"<section class=\"card\"><h2>Triggers</h2><ul>{items}</ul></section>"

    return (
        "<!doctype html>"
        '<html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"<title>{heading}</title>"
        "<style>"
        "body{font-family:ui-sans-serif,system-ui,sans-serif;margin:0;background:#f1f5f9;color:#0f172a;line-height:1.5}"
        "main{max-width:1100px;margin:0 auto;padding:24px}"
        ".stats{display:flex;gap:12px;flex-wrap:wrap;margin:16px 0}"
        ".stat{background:#fff;border:1px solid #cbd5e1;border-radius:8px;padding:10px 14px;font-size:14px}"
        ".card{background:#fff;border:1px solid #cbd5e1;border-radius:8px;padding:16px;margin:16px 0;overflow-x:auto}"
        "table{width:100%;border-collapse:collapse;font-size:13px}"
        "th,td{text-align:left;padding:6px 8px;border-bottom:1px solid #e2e8f0}"
        "th{background:#f8fafc}"
        "code{font-family:ui-monospace,SFMono-Regular,monospace;font-size:12px}"
        ".sev-error td:first-child{color:#b91c1c;font-weight:700}"
        ".sev-warning td:first-child{color:#b45309;font-weight:700}"
        ".muted{color:#64748b}"
        ".diagram svg{max-width:100%;height:auto;display:block}"
        "</style></head><body><main>"
        f"<h1>{heading}</h1>"
        '<div class="stats">'
        f'<div class="stat"><strong>{len(schema.tables)}</strong> tables</div>'
        f'<div class="stat"><strong>{len(schema.views)}</strong> views</div>'
        f'<div class="stat"><strong>{len(schema.triggers)}</strong> triggers</div>'
        f'<div class="stat"><strong>{len(findings)}</strong> findings</div>'
        "</div>"
        f'<section class="card diagram"><h2>ER Diagram</h2>{svg}</section>'
        f'<section class="card"><h2>Audit Findings</h2>{audit_section}</section>'
        f"<h2>Tables</h2>{''.join(table_sections) or '<p class=\"muted\">No tables present.</p>'}"
        f"{views_html}{triggers_html}"
        "</main></body></html>\n"
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sqlite-erd-doc",
        description="Inspect SQLite schemas, audit structural issues, and render ERD docs.",
    )
    parser.add_argument("--db", required=True, help="Path to SQLite database file.")
    parser.add_argument(
        "--format",
        choices=("markdown", "html", "mermaid", "svg", "json", "audit"),
        default="markdown",
        help="Output format.",
    )
    parser.add_argument("--output", help="Write output to file instead of stdout.")
    parser.add_argument(
        "--counts",
        action="store_true",
        help="Include row counts for each table.",
    )
    parser.add_argument(
        "--title",
        help="Optional report or diagram title.",
    )
    parser.add_argument(
        "--fail-on",
        choices=("none", "warning", "error"),
        default="none",
        help="Return exit code 2 if findings meet this severity.",
    )
    return parser


def _should_fail(findings: Sequence[AuditFinding], fail_on: str) -> bool:
    if fail_on == "none":
        return False
    if fail_on == "error":
        return any(f.severity == "error" for f in findings)
    return any(f.severity in ("error", "warning") for f in findings)


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    schema = inspect_database(args.db, include_counts=args.counts)
    findings = audit_schema(schema)

    if args.format == "markdown":
        output = render_markdown(schema, findings, title=args.title)
    elif args.format == "html":
        output = render_html(schema, findings, title=args.title)
    elif args.format == "mermaid":
        output = render_mermaid(schema) + "\n"
    elif args.format == "svg":
        output = render_svg(schema, title=args.title) + "\n"
    elif args.format == "json":
        payload = {
            "schema": asdict(schema),
            "findings": [asdict(f) for f in findings],
        }
        output = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    else:
        lines = [
            f"[{f.severity.upper()}] {f.rule} ({f.table}): {f.message}"
            for f in findings
        ]
        output = ("\n".join(lines) + "\n") if lines else "No structural issues detected.\n"

    if args.output:
        Path(args.output).write_text(output, encoding="utf-8")
    else:
        sys.stdout.write(output)

    return 2 if _should_fail(findings, args.fail_on) else 0


if __name__ == "__main__":
    raise SystemExit(main())
