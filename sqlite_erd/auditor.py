from __future__ import annotations

from dataclasses import dataclass

from .inspector import SchemaInfo, TableInfo


@dataclass(frozen=True)
class AuditFinding:
    severity: str
    rule: str
    table: str
    message: str
    detail: str = ""


def _is_prefix(short: tuple[str, ...], long: tuple[str, ...]) -> bool:
    if not short or len(short) > len(long):
        return False
    return tuple(c.lower() for c in short) == tuple(
        c.lower() for c in long[: len(short)]
    )


def _covering_prefixes(table: TableInfo) -> list[tuple[str, ...]]:
    prefixes: list[tuple[str, ...]] = []
    if table.primary_key:
        prefixes.append(table.primary_key)
    for idx in table.indexes:
        if idx.columns and not idx.partial:
            prefixes.append(idx.columns)
    return prefixes


def audit_schema(schema: SchemaInfo) -> list[AuditFinding]:
    findings: list[AuditFinding] = []

    for table in schema.tables:
        if not table.primary_key:
            findings.append(
                AuditFinding(
                    severity="error",
                    rule="missing_pk",
                    table=table.name,
                    message=f"Table '{table.name}' has no explicit primary key.",
                    detail="Add a PRIMARY KEY constraint for row identity and foreign key targets.",
                )
            )

        prefixes = _covering_prefixes(table)
        for fk in table.foreign_keys:
            if not any(_is_prefix(fk.from_columns, p) for p in prefixes):
                cols = ", ".join(fk.from_columns)
                findings.append(
                    AuditFinding(
                        severity="warning",
                        rule="unindexed_fk",
                        table=table.name,
                        message=(
                            f"Foreign key ({cols}) -> {fk.to_table} "
                            f"on '{table.name}' has no supporting index."
                        ),
                        detail=f"CREATE INDEX idx_{table.name}_{'_'.join(fk.from_columns)} ON {table.name}({cols});",
                    )
                )

        # Partial indexes cover only a subset of rows, so exclude them from prefix redundancy.
        full_indexes = [idx for idx in table.indexes if idx.columns and not idx.partial]
        reported: set[tuple[str, str]] = set()
        for i, a in enumerate(full_indexes):
            for j, b in enumerate(full_indexes):
                if i == j:
                    continue
                if not _is_prefix(a.columns, b.columns):
                    continue
                if a.unique and not b.unique:
                    continue
                pair_key = (a.name, b.name)
                reverse_key = (b.name, a.name)
                if a.columns == b.columns and reverse_key in reported:
                    continue
                if pair_key in reported:
                    continue
                # Avoid blaming SQLite's autoindex when a user index duplicates it.
                if a.origin == "pk" and b.origin != "pk":
                    continue
                reported.add(pair_key)
                a_cols = ", ".join(a.columns)
                b_cols = ", ".join(b.columns)
                findings.append(
                    AuditFinding(
                        severity="warning",
                        rule="duplicate_prefix_index",
                        table=table.name,
                        message=(
                            f"Index '{a.name}' ({a_cols}) is covered as a prefix by "
                            f"'{b.name}' ({b_cols})."
                        ),
                        detail=f"Review whether '{a.name}' can be dropped to reduce write overhead.",
                    )
                )

    return findings
