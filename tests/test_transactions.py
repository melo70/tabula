"""Unit tests for StagingBuffer, RowKey, CommitPreview, and transactional commits."""

from __future__ import annotations

import pytest

from tabula.core.transactions import RowChangeKind, RowKey, StagingBuffer
from tabula.db.connection import ReadOnlyDatabaseError, SQLiteConnection, quote_ident
from tabula.db.repository import SQLiteRepository


def _make_repo() -> SQLiteRepository:
    conn = SQLiteConnection(":memory:")
    conn.execute(
        'CREATE TABLE "user""items" ('
        "id INTEGER PRIMARY KEY, "
        "name TEXT NOT NULL, "
        "qty INTEGER DEFAULT 1"
        ")"
    )
    conn.execute('INSERT INTO "user""items" (id, name, qty) VALUES (1, \'Alpha\', 10)')
    conn.execute('INSERT INTO "user""items" (id, name, qty) VALUES (2, \'Beta\', 20)')
    conn.execute("CREATE TABLE notes (body TEXT)")
    conn.execute("INSERT INTO notes (body) VALUES ('hello')")
    return SQLiteRepository(conn)


def test_quote_ident_escapes_double_quotes_and_rejects_nul() -> None:
    assert quote_ident('my"table') == '"my""table"'
    with pytest.raises(ValueError):
        quote_ident("bad\x00name")


def test_staging_update_reverts_when_edited_back_to_original() -> None:
    buf = StagingBuffer()
    rk = RowKey("users", (("id", 1),))

    buf.stage_update(rk, "name", "Alice", "Alicia")
    assert buf.get_row_status(rk) == RowChangeKind.UPDATE
    assert buf.get_cell_override(rk, "name") == (True, "Alicia")
    assert buf.total_changes == 1

    # Editing back to original value clears the staged change automatically
    buf.stage_update(rk, "name", "Alice", "Alice")
    assert buf.get_row_status(rk) is None
    assert buf.is_empty


def test_staging_commit_preview_orders_delete_update_insert_and_warns_rowid() -> None:
    buf = StagingBuffer()
    rk_del = RowKey("users", (("id", 1),))
    rk_upd = RowKey("notes", (("_rowid_", 1),), uses_rowid=True)

    buf.stage_insert("users", {"id": 3, "name": "Charlie"})
    buf.stage_update(rk_upd, "body", "hello", "world")
    buf.stage_delete(rk_del, {"id": 1, "name": "Alice"})

    preview = buf.build_commit_preview(inline_literals=True)
    assert preview.deletes == 1
    assert preview.updates == 1
    assert preview.inserts == 1
    assert preview.total_rows == 3
    assert [s.kind for s in preview.statements] == [
        RowChangeKind.DELETE,
        RowChangeKind.UPDATE,
        RowChangeKind.INSERT,
    ]
    assert any("_rowid_" in w for w in preview.warnings)
    assert preview.full_script.startswith("BEGIN IMMEDIATE;\n")
    assert preview.full_script.endswith("\nCOMMIT;")
    assert "DELETE FROM \"users\" WHERE \"id\" = 1;" in preview.full_script
    assert "UPDATE \"notes\" SET \"body\" = 'world' WHERE _rowid_ = 1 AND \"body\" = 'hello';" in preview.full_script


def test_staging_skips_update_for_row_also_marked_deleted() -> None:
    buf = StagingBuffer()
    rk = RowKey("users", (("id", 1),))
    buf.stage_update(rk, "name", "A", "B")
    buf.stage_delete(rk, {"id": 1, "name": "A"})

    preview = buf.build_commit_preview()
    assert preview.deletes == 1
    assert preview.updates == 0
    assert len(preview.statements) == 1
    assert preview.statements[0].kind == RowChangeKind.DELETE


def test_atomic_commit_persists_and_rolls_back_on_constraint_error() -> None:
    repo = _make_repo()
    try:
        buf = StagingBuffer()
        rk1 = RowKey('user"items', (("id", 1),))
        rk2 = RowKey('user"items', (("id", 2),))

        buf.stage_update(rk1, "name", "Alpha", "Alpha Updated")
        buf.stage_delete(rk2, {"id": 2, "name": "Beta", "qty": 20})
        buf.stage_insert('user"items', {"id": 3, "name": "Gamma", "qty": 30})

        stmts, _ = buf.build_statements()
        result = repo.execute_transaction_batch(stmts)
        assert result.statements_executed == 3
        assert result.rows_affected == 3

        page = repo.fetch_table_page('user"items', order_by="id")
        assert page.rows == ((1, "Alpha Updated", 10), (3, "Gamma", 30))

        # Now attempt a failing batch (NOT NULL violation) and verify rollback
        bad_buf = StagingBuffer()
        bad_buf.stage_update(rk1, "qty", 10, 999)
        bad_buf.stage_insert('user"items', {"id": 4, "name": None, "qty": 1})
        bad_stmts, _ = bad_buf.build_statements()
        with pytest.raises(Exception):
            repo.execute_transaction_batch(bad_stmts)

        # Row 1 qty must still be 10 (rolled back)
        page_after = repo.fetch_table_page('user"items', order_by="id")
        assert page_after.rows[0][2] == 10
    finally:
        repo.close()


def test_read_only_connection_blocks_writes(tmp_path) -> None:
    db_file = tmp_path / "ro.sqlite"
    rw = SQLiteConnection(str(db_file))
    rw.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, v TEXT)")
    rw.execute("INSERT INTO t VALUES (1, 'ok')")
    rw.close()

    ro_conn = SQLiteConnection(str(db_file), read_only=True)
    ro_repo = SQLiteRepository(ro_conn)
    try:
        page = ro_repo.fetch_table_page("t")
        assert page.rows == ((1, "ok"),)
        assert page.is_editable is False
        with pytest.raises(ReadOnlyDatabaseError):
            ro_repo.execute_sql("INSERT INTO t VALUES (2, 'nope')")
    finally:
        ro_repo.close()
