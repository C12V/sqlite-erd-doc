from __future__ import annotations

import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from sqlite_erd import (
    audit_schema,
    inspect_database,
    quote_ident,
    render_mermaid,
    render_svg,
)
from sqlite_erd.cli import main, render_html, render_markdown


def _create_sample_db(path: Path) -> None:
    conn = sqlite3.connect(path)
    try:
        conn.executescript(
            """
            PRAGMA foreign_keys = ON;

            CREATE TABLE users (
                id INTEGER PRIMARY KEY,
                email TEXT NOT NULL UNIQUE,
                manager_id INTEGER REFERENCES users(id)
            );

            CREATE TABLE roles (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL UNIQUE
            );

            CREATE TABLE user_roles (
                user_id INTEGER NOT NULL,
                role_id INTEGER NOT NULL,
                PRIMARY KEY (user_id, role_id),
                FOREIGN KEY (user_id) REFERENCES users(id),
                FOREIGN KEY (role_id) REFERENCES roles(id)
            );

            CREATE TABLE orders (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL,
                total_cents INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users(id)
            );

            CREATE INDEX idx_orders_user ON orders(user_id);
            CREATE INDEX idx_orders_user_created ON orders(user_id, created_at);

            CREATE TABLE audit_log (
                event_time TEXT NOT NULL,
                payload TEXT
            );

            CREATE VIEW active_orders AS
                SELECT id, user_id, total_cents FROM orders WHERE total_cents > 0;

            CREATE TRIGGER trg_orders_audit AFTER INSERT ON orders
            BEGIN
                INSERT INTO audit_log(event_time, payload) VALUES (NEW.created_at, 'order');
            END;

            INSERT INTO users(id, email, manager_id) VALUES (1, 'ana@example.com', NULL);
            INSERT INTO users(id, email, manager_id) VALUES (2, 'bruno@example.com', 1);
            INSERT INTO orders(id, user_id, total_cents, created_at) VALUES (10, 1, 2500, '2026-01-01');
            """
        )
        conn.commit()
    finally:
        conn.close()


class TestSqliteErd(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "sample.db"
        _create_sample_db(self.db_path)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_quote_ident_escapes_double_quotes(self) -> None:
        self.assertEqual(quote_ident('order "items"'), '"order ""items"""')

    def test_inspect_extracts_objects(self) -> None:
        schema = inspect_database(self.db_path)
        self.assertEqual(
            [t.name for t in schema.tables],
            ["audit_log", "orders", "roles", "user_roles", "users"],
        )
        self.assertEqual([v.name for v in schema.views], ["active_orders"])
        self.assertEqual([t.name for t in schema.triggers], ["trg_orders_audit"])

    def test_inspect_row_counts(self) -> None:
        schema = inspect_database(self.db_path, include_counts=True)
        by_name = {t.name: t for t in schema.tables}
        self.assertEqual(by_name["users"].row_count, 2)
        self.assertEqual(by_name["orders"].row_count, 1)

    def test_composite_primary_key_order(self) -> None:
        schema = inspect_database(self.db_path)
        by_name = {t.name: t for t in schema.tables}
        self.assertEqual(by_name["user_roles"].primary_key, ("user_id", "role_id"))

    def test_self_referencing_fk_detected(self) -> None:
        schema = inspect_database(self.db_path)
        by_name = {t.name: t for t in schema.tables}
        fks = by_name["users"].foreign_keys
        self.assertEqual(len(fks), 1)
        self.assertEqual(fks[0].from_columns, ("manager_id",))
        self.assertEqual(fks[0].to_table, "users")
        self.assertEqual(fks[0].to_columns, ("id",))

    def test_audit_detects_missing_pk(self) -> None:
        schema = inspect_database(self.db_path)
        findings = audit_schema(schema)
        missing = [f for f in findings if f.rule == "missing_pk"]
        self.assertEqual([f.table for f in missing], ["audit_log"])
        self.assertEqual(missing[0].severity, "error")

    def test_audit_detects_unindexed_fk(self) -> None:
        schema = inspect_database(self.db_path)
        findings = audit_schema(schema)
        unindexed = [(f.table, f.message) for f in findings if f.rule == "unindexed_fk"]
        tables = {tbl for tbl, _ in unindexed}
        self.assertIn("users", tables)
        self.assertIn("user_roles", tables)
        self.assertNotIn("orders", tables)

    def test_audit_detects_duplicate_prefix_index(self) -> None:
        schema = inspect_database(self.db_path)
        findings = audit_schema(schema)
        dups = [f for f in findings if f.rule == "duplicate_prefix_index"]
        self.assertTrue(any("idx_orders_user" in f.message for f in dups))

    def test_mermaid_output_contains_entities_and_relations(self) -> None:
        schema = inspect_database(self.db_path)
        diagram = render_mermaid(schema)
        self.assertTrue(diagram.startswith("erDiagram"))
        self.assertIn("orders {", diagram)
        self.assertIn("users ||--o{ users", diagram)
        self.assertIn("PK,FK", diagram)

    def test_svg_output_is_well_formed_and_contains_tables(self) -> None:
        schema = inspect_database(self.db_path)
        svg = render_svg(schema, title="Sample ERD")
        self.assertIn("<svg ", svg)
        self.assertIn("</svg>", svg)
        self.assertIn("Sample ERD", svg)
        self.assertIn("user_roles", svg)
        self.assertIn('marker-end="url(#fk-arrow)"', svg)

    def test_empty_database(self) -> None:
        empty_path = Path(self._tmp.name) / "empty.db"
        sqlite3.connect(empty_path).close()
        schema = inspect_database(empty_path)
        self.assertEqual(schema.tables, ())
        self.assertEqual(audit_schema(schema), [])
        self.assertEqual(render_mermaid(schema), "erDiagram")
        self.assertIn("No tables found", render_svg(schema))

    def test_spaces_and_special_identifiers(self) -> None:
        special_path = Path(self._tmp.name) / "special.db"
        conn = sqlite3.connect(special_path)
        try:
            conn.execute('CREATE TABLE "order items" ("item id" INTEGER PRIMARY KEY, "user ref" INTEGER)')
            conn.commit()
        finally:
            conn.close()
        schema = inspect_database(special_path, include_counts=True)
        self.assertEqual(schema.tables[0].name, "order items")
        self.assertEqual(schema.tables[0].row_count, 0)
        diagram = render_mermaid(schema)
        self.assertIn("order_items {", diagram)
        self.assertIn("item_id", diagram)

    def test_html_escapes_untrusted_identifiers(self) -> None:
        xss_path = Path(self._tmp.name) / "xss.db"
        conn = sqlite3.connect(xss_path)
        try:
            conn.execute('CREATE TABLE "<script>alert(1)</script>" ("<img src=x>" TEXT)')
            conn.commit()
        finally:
            conn.close()
        schema = inspect_database(xss_path)
        findings = audit_schema(schema)
        html_doc = render_html(schema, findings, title="<b>Report</b>")
        self.assertNotIn("<script>alert(1)</script>", html_doc)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", html_doc)
        self.assertNotIn("<img src=x>", html_doc)
        self.assertIn("&lt;b&gt;Report&lt;/b&gt;", html_doc)

    def test_markdown_report_contains_sections(self) -> None:
        schema = inspect_database(self.db_path, include_counts=True)
        md = render_markdown(schema, audit_schema(schema))
        self.assertIn("## ER Diagram", md)
        self.assertIn("## Audit Findings", md)
        self.assertIn("### `orders` (1 rows)", md)
        self.assertIn("`idx_orders_user_created`", md)

    def test_cli_json_output_and_fail_on(self) -> None:
        out_path = Path(self._tmp.name) / "report.json"
        code = main(["--db", str(self.db_path), "--format", "json", "--output", str(out_path)])
        self.assertEqual(code, 0)
        payload = json.loads(out_path.read_text(encoding="utf-8"))
        self.assertIn("schema", payload)
        self.assertIn("findings", payload)

        fail_code = main(
            ["--db", str(self.db_path), "--format", "audit", "--output", str(out_path), "--fail-on", "error"]
        )
        self.assertEqual(fail_code, 2)

    def test_missing_database_raises(self) -> None:
        with self.assertRaises(FileNotFoundError):
            inspect_database(Path(self._tmp.name) / "does_not_exist.db")


if __name__ == "__main__":
    unittest.main()
