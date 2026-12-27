from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
import sqlite3
from typing import Any


def quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


@dataclass(frozen=True)
class ColumnInfo:
    name: str
    col_type: str
    notnull: bool
    default_value: Any
    pk_position: int


@dataclass(frozen=True)
class ForeignKeyInfo:
    fk_id: int
    from_table: str
    from_columns: tuple[str, ...]
    to_table: str
    to_columns: tuple[str, ...]
    on_update: str
    on_delete: str


@dataclass(frozen=True)
class IndexInfo:
    name: str
    unique: bool
    origin: str
    partial: bool
    columns: tuple[str, ...]


@dataclass(frozen=True)
class TableInfo:
    name: str
    sql: str
    columns: tuple[ColumnInfo, ...] = ()
    foreign_keys: tuple[ForeignKeyInfo, ...] = ()
    indexes: tuple[IndexInfo, ...] = ()
    row_count: int | None = None

    @property
    def primary_key(self) -> tuple[str, ...]:
        pk_cols = sorted(
            (c for c in self.columns if c.pk_position > 0),
            key=lambda c: c.pk_position,
        )
        return tuple(c.name for c in pk_cols)

    @property
    def fk_column_names(self) -> frozenset[str]:
        names: set[str] = set()
        for fk in self.foreign_keys:
            names.update(fk.from_columns)
        return frozenset(names)


@dataclass(frozen=True)
class ViewInfo:
    name: str
    sql: str


@dataclass(frozen=True)
class TriggerInfo:
    name: str
    table_name: str
    sql: str


@dataclass(frozen=True)
class SchemaInfo:
    source: str
    tables: tuple[TableInfo, ...] = field(default_factory=tuple)
    views: tuple[ViewInfo, ...] = field(default_factory=tuple)
    triggers: tuple[TriggerInfo, ...] = field(default_factory=tuple)


def _read_columns(conn: sqlite3.Connection, table_name: str) -> tuple[ColumnInfo, ...]:
    rows = conn.execute(f"PRAGMA table_info({quote_ident(table_name)})").fetchall()
    return tuple(
        ColumnInfo(
            name=str(row[1]),
            col_type=str(row[2] or ""),
            notnull=bool(row[3]),
            default_value=row[4],
            pk_position=int(row[5]),
        )
        for row in rows
    )


def _read_foreign_keys(
    conn: sqlite3.Connection, table_name: str
) -> tuple[ForeignKeyInfo, ...]:
    rows = conn.execute(
        f"PRAGMA foreign_key_list({quote_ident(table_name)})"
    ).fetchall()
    grouped: dict[int, list[sqlite3.Row | tuple[Any, ...]]] = {}
    for row in rows:
        grouped.setdefault(int(row[0]), []).append(row)

    fks: list[ForeignKeyInfo] = []
    for fk_id in sorted(grouped):
        parts = sorted(grouped[fk_id], key=lambda r: int(r[1]))
        first = parts[0]
        fks.append(
            ForeignKeyInfo(
                fk_id=fk_id,
                from_table=table_name,
                from_columns=tuple(str(r[3]) for r in parts),
                to_table=str(first[2]),
                to_columns=tuple(str(r[4] or "") for r in parts),
                on_update=str(first[5] or "NO ACTION"),
                on_delete=str(first[6] or "NO ACTION"),
            )
        )
    return tuple(fks)


def _read_indexes(conn: sqlite3.Connection, table_name: str) -> tuple[IndexInfo, ...]:
    rows = conn.execute(f"PRAGMA index_list({quote_ident(table_name)})").fetchall()
    indexes: list[IndexInfo] = []
    for row in rows:
        idx_name = str(row[1])
        idx_cols_raw = conn.execute(
            f"PRAGMA index_info({quote_ident(idx_name)})"
        ).fetchall()
        idx_cols = tuple(
            str(col[2])
            for col in sorted(idx_cols_raw, key=lambda r: int(r[0]))
            if col[2] is not None
        )
        indexes.append(
            IndexInfo(
                name=idx_name,
                unique=bool(row[2]),
                origin=str(row[3] or "c"),
                partial=bool(row[4]),
                columns=idx_cols,
            )
        )
    return tuple(indexes)


def _read_row_count(conn: sqlite3.Connection, table_name: str) -> int:
    row = conn.execute(f"SELECT COUNT(*) FROM {quote_ident(table_name)}").fetchone()
    return int(row[0]) if row else 0


def _inspect_connection(
    conn: sqlite3.Connection,
    source: str,
    include_counts: bool,
) -> SchemaInfo:
    rows = conn.execute(
        """
        SELECT type, name, tbl_name, sql
        FROM sqlite_master
        WHERE type IN (?, ?, ?)
          AND name NOT LIKE ?
        ORDER BY type, name
        """,
        ("table", "view", "trigger", "sqlite_%"),
    ).fetchall()

    tables: list[TableInfo] = []
    views: list[ViewInfo] = []
    triggers: list[TriggerInfo] = []

    for obj_type, name, tbl_name, sql in rows:
        name_str = str(name)
        sql_str = str(sql or "")
        if obj_type == "table":
            row_count = (
                _read_row_count(conn, name_str) if include_counts else None
            )
            tables.append(
                TableInfo(
                    name=name_str,
                    sql=sql_str,
                    columns=_read_columns(conn, name_str),
                    foreign_keys=_read_foreign_keys(conn, name_str),
                    indexes=_read_indexes(conn, name_str),
                    row_count=row_count,
                )
            )
        elif obj_type == "view":
            views.append(ViewInfo(name=name_str, sql=sql_str))
        elif obj_type == "trigger":
            triggers.append(
                TriggerInfo(
                    name=name_str,
                    table_name=str(tbl_name),
                    sql=sql_str,
                )
            )

    return SchemaInfo(
        source=source,
        tables=tuple(tables),
        views=tuple(views),
        triggers=tuple(triggers),
    )


def inspect_database(
    target: str | Path | sqlite3.Connection,
    include_counts: bool = False,
) -> SchemaInfo:
    if isinstance(target, sqlite3.Connection):
        return _inspect_connection(target, "<connection>", include_counts)

    path = Path(target)
    if not path.exists():
        raise FileNotFoundError(f"Database not found: {path}")

    uri = f"file:{path.resolve().as_posix()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    try:
        return _inspect_connection(conn, str(path), include_counts)
    finally:
        conn.close()
