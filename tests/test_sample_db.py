"""Integration tests for examples/sample_store.sqlite and examples/create_sample_db.py."""

from __future__ import annotations

import importlib.util
from pathlib import Path

from tabula.db.connection import SQLiteConnection
from tabula.db.repository import SQLiteRepository

REPO_ROOT = Path(__file__).resolve().parent.parent
SAMPLE_DB_PATH = REPO_ROOT / "examples" / "sample_store.sqlite"
GENERATOR_PATH = REPO_ROOT / "examples" / "create_sample_db.py"


def test_committed_sample_database_integrity_and_schema() -> None:
    assert SAMPLE_DB_PATH.exists(), "examples/sample_store.sqlite must exist"

    conn = SQLiteConnection(str(SAMPLE_DB_PATH), read_only=True)
    repo = SQLiteRepository(conn)
    try:
        assert repo.run_integrity_check() == ["ok"]
        assert conn.fetchall("PRAGMA foreign_key_check") == []

        tree = repo.load_schema_tree()
        table_names = {t.name for t in tree.tables}
        assert {
            "categories",
            "customers",
            "products",
            "sales",
            "sale_items",
            "app_settings",
            "audit_log",
        }.issubset(table_names)
        assert {v.name for v in tree.views} == {"v_sales_summary", "v_product_revenue"}
        assert len(tree.indexes) >= 5
        assert {tr.name for tr in tree.triggers} == {
            "trg_products_price_audit",
            "trg_sales_status_audit",
        }

        # Verify WITHOUT ROWID & PK-less _rowid_ metadata
        settings = repo.get_table_details("app_settings")
        assert settings.has_rowid is False
        assert settings.primary_key_columns == ("setting_key",)

        audit = repo.get_table_details("audit_log")
        assert audit.has_rowid is True
        assert audit.primary_key_columns == ()

        # Verify multi-page table (sale_items > 50 rows)
        page1 = repo.fetch_table_page("sale_items", limit=50, offset=0)
        page2 = repo.fetch_table_page("sale_items", limit=50, offset=50)
        assert page1.total_rows == 61
        assert len(page1.rows) == 50
        assert len(page2.rows) == 11
    finally:
        repo.close()


def test_sample_db_generator_is_reproducible_and_triggers_work(tmp_path: Path) -> None:
    spec = importlib.util.spec_from_file_location("create_sample_db", GENERATOR_PATH)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    out_db = tmp_path / "fresh_store.sqlite"
    mod.create_sample_database(out_db)

    conn = SQLiteConnection(str(out_db))
    repo = SQLiteRepository(conn)
    try:
        before_logs = repo.fetch_table_page("audit_log").total_rows
        assert before_logs == 4  # 3 seed rows + 1 initial price-change trigger row

        # Trigger trg_sales_status_audit by updating a pending sale to paid
        repo.execute_sql("UPDATE sales SET status = 'paid' WHERE status = 'pending' AND id = 23")
        after_logs = repo.fetch_table_page("audit_log").total_rows
        assert after_logs == 5
    finally:
        repo.close()
