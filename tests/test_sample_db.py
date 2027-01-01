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
            "payment_types",
            "customers",
            "products",
            "sales",
            "sale_items",
            "app_settings",
            "audit_log",
        }.issubset(table_names)
        assert {v.name for v in tree.views} == {
            "v_sales_summary",
            "v_product_revenue",
            "v_payment_type_stats",
        }
        assert len(tree.indexes) >= 6
        assert {tr.name for tr in tree.triggers} == {
            "trg_products_price_audit",
            "trg_sales_status_audit",
        }

        # Verify scaled row counts
        assert repo.fetch_table_page("categories", limit=50).total_rows == 24
        assert repo.fetch_table_page("payment_types", limit=50).total_rows == 10
        assert repo.fetch_table_page("customers", limit=50).total_rows == 1000
        assert repo.fetch_table_page("products", limit=50).total_rows == 1000
        assert repo.fetch_table_page("sales", limit=50).total_rows == 400
        assert repo.fetch_table_page("sale_items", limit=50).total_rows >= 800

        # Verify sales foreign key to payment_types
        sales_details = repo.get_table_details("sales")
        fk_refs = {(fk.from_col, fk.ref_table) for fk in sales_details.foreign_keys}
        assert ("customer_id", "customers") in fk_refs
        assert ("payment_type_id", "payment_types") in fk_refs

        # Verify WITHOUT ROWID & PK-less _rowid_ metadata
        settings = repo.get_table_details("app_settings")
        assert settings.has_rowid is False
        assert settings.primary_key_columns == ("setting_key",)

        audit = repo.get_table_details("audit_log")
        assert audit.has_rowid is True
        assert audit.primary_key_columns == ()

        # Verify pagination across 1,000 products (20 pages of 50)
        page1 = repo.fetch_table_page("products", limit=50, offset=0)
        page20 = repo.fetch_table_page("products", limit=50, offset=950)
        assert page1.total_rows == 1000
        assert len(page1.rows) == 50
        assert len(page20.rows) == 50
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
        pending_row = conn.fetchone("SELECT id FROM sales WHERE status = 'pending' LIMIT 1")
        assert pending_row is not None
        repo.execute_sql("UPDATE sales SET status = 'paid' WHERE id = ?", (int(pending_row[0]),))
        after_logs = repo.fetch_table_page("audit_log").total_rows
        assert after_logs == 5
    finally:
        repo.close()
