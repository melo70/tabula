"""Dedicated security & data-integrity hardening test suite (SEC-01 .. SEC-11)."""

from __future__ import annotations

import os
import sqlite3
import stat
import subprocess
from pathlib import Path

import pytest

from tabula.app import TabulaApp
from tabula.config import AppConfig, ConfigStore, UserPreferences
from tabula.core.transactions import RowKey, StagingBuffer
from tabula.db.connection import (
    ReadOnlyDatabaseError,
    SQLiteConnection,
    SQLiteError,
    format_sql_literal,
)
from tabula.db.repository import SQLiteRepository, StatementKind, classify_sql
from tabula.patterns.strategy import CsvExportStrategy, TsvExportStrategy
from tabula.ui.renderer import sanitize_single_line
from tabula.ui.widgets.modal import ConfirmModal, TextModal


def test_sec01_readonly_authorizer_blocks_pragma_off_attach_uri_and_writable_cte(tmp_path: Path) -> None:
    db_file = tmp_path / "prod.sqlite"
    other_file = tmp_path / "attached.sqlite"
    raw = sqlite3.connect(db_file)
    raw.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT)")
    raw.execute("INSERT INTO items VALUES (1, 'safe')")
    raw.commit()
    raw.close()

    # Even if caller passes a rw URI with read_only=True, mode=ro + authorizer are enforced!
    conn = SQLiteConnection(f"file:{db_file}?mode=rwc", read_only=True)
    repo = SQLiteRepository(conn)
    try:
        # Legitimate reads & introspection PRAGMAs still work
        assert repo.execute_sql("SELECT name FROM items").rows == (("safe",),)
        assert len(repo.get_table_details("items").columns) == 2
        assert repo.run_integrity_check() == ["ok"]

        # PRAGMA query_only = OFF must be denied by authorizer
        with pytest.raises(ReadOnlyDatabaseError):
            repo.execute_sql("PRAGMA query_only = OFF")

        # ATTACH DATABASE must be denied by authorizer (cannot create external files)
        with pytest.raises(ReadOnlyDatabaseError):
            repo.execute_sql(f"ATTACH DATABASE '{other_file}' AS ext")
        assert not other_file.exists()

        # Writable CTE must be classified as WRITE and denied
        wcte = "WITH x AS (SELECT 2 AS id, 'bad' AS name) INSERT INTO items SELECT * FROM x"
        assert classify_sql(wcte) == StatementKind.WRITE
        with pytest.raises(ReadOnlyDatabaseError):
            repo.execute_sql(wcte)
    finally:
        repo.close()


def test_sec02_null_pk_alias_spoofing_and_rowid_optimistic_concurrency(tmp_path: Path) -> None:
    # 1. RowKey refuses NULL PK columns (prevents multi-row WHERE pk IS NULL wipe)
    rk_null = RowKey("t", (("k", None),))
    with pytest.raises(ValueError, match="NULL"):
        rk_null.where_clause()

    conn = SQLiteConnection(":memory:")
    conn.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, age INTEGER, name TEXT)")
    conn.execute("INSERT INTO users VALUES (1, 99, 'Alice'), (2, 1, 'Bob')")
    conn.execute("CREATE TABLE logs (msg TEXT)")
    conn.execute("INSERT INTO logs VALUES ('original')")
    repo = SQLiteRepository(conn)
    try:
        # 2. Alias spoofing `SELECT age AS id, name FROM users` must NOT be marked editable!
        res = repo.execute_sql("SELECT age AS id, name FROM users")
        assert res.is_editable is False
        assert all(rk is None for rk in res.row_keys)

        # 3. Optimistic concurrency check on _rowid_ catches concurrent modification / VACUUM
        page = repo.fetch_table_page("logs")
        rk = page.row_keys[0]
        assert rk is not None and rk.uses_rowid is True

        buf = StagingBuffer()
        buf.stage_update(rk, "msg", "original", "mine")
        stmts, _ = buf.build_statements()

        # Simulate concurrent writer modifying the row before our commit
        conn.execute("UPDATE logs SET msg = 'concurrent_change' WHERE _rowid_ = 1")
        with pytest.raises(SQLiteError, match="Concurrency conflict"):
            repo.execute_transaction_batch(stmts)

        # Concurrent writer's value must NOT be overwritten
        assert repo.fetch_table_page("logs").rows == (("concurrent_change",),)
    finally:
        repo.close()


def test_sec03_and_sec04_fk_trusted_schema_recursive_view_and_where_filter() -> None:
    conn = SQLiteConnection(":memory:")
    repo = SQLiteRepository(conn)
    try:
        # Foreign keys enabled by default
        assert repo.get_metrics().foreign_keys is True
        # trusted_schema disabled by default
        ts = conn.fetchone("PRAGMA trusted_schema")
        assert ts is not None and int(ts[0]) == 0

        conn.execute("CREATE TABLE p (id INTEGER PRIMARY KEY)")
        conn.execute("CREATE TABLE c (id INTEGER PRIMARY KEY, pid INTEGER REFERENCES p(id))")
        conn.execute("INSERT INTO p VALUES (1)")
        conn.execute("INSERT INTO c VALUES (10, 1)")
        # Deleting referenced parent fails due to active FK enforcement
        with pytest.raises(SQLiteError):
            conn.execute("DELETE FROM p WHERE id = 1")

        # Infinite recursive view must NOT hang load_schema_tree() on open
        conn.execute(
            "CREATE VIEW v_bomb AS "
            "WITH RECURSIVE r(n) AS (SELECT 1 UNION ALL SELECT n+1 FROM r) SELECT n FROM r"
        )
        tree = repo.load_schema_tree()
        assert any(v.name == "v_bomb" and v.row_count is None for v in tree.views)

        # query_step_limit interrupts runaway queries cleanly
        with pytest.raises(SQLiteError):
            with conn.query_step_limit(50_000):
                conn.fetchall("SELECT * FROM v_bomb")

        # WHERE filter rejects multi-statement `;` and wraps predicates in parentheses
        with pytest.raises(SQLiteError, match="multiple SQL statements"):
            repo.fetch_table_page("p", where_clause="id = 1; DROP TABLE p")
    finally:
        repo.close()


def test_sec05_and_sec06_csv_formula_neutralization_and_lossless_sql_literals() -> None:
    cols = ("name", "formula", "amount", "note")
    rows = [
        ("Alice", "=CMD|' /C calc'!A0", -42.5, "+SUM(A1:A2)"),
        ("Bob", "@HYPERLINK(\"http://x\")", -7, "-EVIL()"),
    ]
    csv_out = CsvExportStrategy().export(cols, rows)
    lines = csv_out.splitlines()
    # Formulas neutralized with leading apostrophe, pure negative numbers preserved
    assert "'=CMD|" in lines[1]
    assert "'+SUM(A1:A2)" in lines[1]
    assert ",-42.5," in lines[1]
    assert "'@HYPERLINK" in lines[2]
    assert ",-7," in lines[2]
    assert "'-EVIL()" in lines[2]

    tsv_out = TsvExportStrategy().export(cols, rows)
    assert "'=CMD|" in tsv_out

    # Lossless SQL literals for NaN, +/-Inf, and NUL bytes
    assert format_sql_literal(float("nan")) == "NULL"
    assert format_sql_literal(float("inf")) == "9e999"
    assert format_sql_literal(float("-inf")) == "-9e999"
    nul_lit = format_sql_literal("a\x00b")
    assert nul_lit.startswith("CAST(X'") and nul_lit.endswith("' AS TEXT)")
    # Round-trip in real SQLite preserves the NUL byte!
    raw = sqlite3.connect(":memory:")
    assert raw.execute(f"SELECT {nul_lit}").fetchone()[0] == "a\x00b"
    raw.close()


def test_sec07_safe_file_overwrite_db_guard_bounded_read_and_config_perms(tmp_path: Path) -> None:
    # 1. ConfigStore writes atomically with owner-only 0600 permissions
    cfg_path = tmp_path / "config.json"
    store = ConfigStore(cfg_path)
    store.save(UserPreferences(theme="dracula"))
    mode = stat.S_IMODE(os.stat(cfg_path).st_mode)
    assert mode == 0o600

    # 2. App blocks overwriting the open SQLite DB file and asks confirmation on existing files
    db_file = tmp_path / "app.sqlite"
    raw = sqlite3.connect(db_file)
    raw.execute("CREATE TABLE t (id INTEGER PRIMARY KEY)")
    raw.commit()
    raw.close()

    app = TabulaApp(AppConfig(db_path=str(db_file), config_path=cfg_path))
    try:
        app.state.active_sql_tab.set_text("SELECT 1;")
        # Attempt to overwrite the currently open DB file -> Error modal, DB intact!
        app._save_sql_to_path(str(db_file))
        assert isinstance(app.active_modal, TextModal)
        assert db_file.read_bytes().startswith(b"SQLite format 3\x00")
        app.close_modal()

        # Attempt to overwrite an existing file -> ConfirmModal (danger=True, default_yes=False)
        existing = tmp_path / "important.sql"
        existing.write_text("KEEP ME", encoding="utf-8")
        app._save_sql_to_path(str(existing))
        assert isinstance(app.active_modal, ConfirmModal)
        assert app.active_modal.is_danger is True
        assert app.active_modal.selected_yes is False
        app.handle_key(13)  # Enter picks default No -> file NOT overwritten!
        assert existing.read_text(encoding="utf-8") == "KEEP ME"

        # Reading a directory (non-regular file) is rejected safely
        app._load_sql_from_path(str(tmp_path))
        assert isinstance(app.active_modal, TextModal)
        app.close_modal()
    finally:
        app.close()


def test_sec08_sec09_sec11_query_row_cap_unicode_sanitization_and_install_script(tmp_path: Path) -> None:
    # 1. Query row cap prevents unbounded fetchall OOM
    conn = SQLiteConnection(":memory:")
    repo = SQLiteRepository(conn)
    try:
        res = repo.execute_sql(
            "WITH RECURSIVE cnt(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM cnt WHERE x < 50) SELECT x FROM cnt",
            max_rows=10,
        )
        assert len(res.rows) == 10
        assert res.truncated is True
    finally:
        repo.close()

    # 2. sanitize_single_line strips ANSI escapes, BiDi overrides, and combining marks
    hostile = "safe\x1b[31mRED\u202eSPOOF\u0301\u0308ok"
    cleaned = sanitize_single_line(hostile)
    assert "\x1b" not in cleaned
    assert "\u202e" not in cleaned
    assert "\u0301" not in cleaned
    assert "\u0308" not in cleaned

    # 3. install-man.sh rejects empty --prefix
    repo_root = Path(__file__).resolve().parent.parent
    proc = subprocess.run(
        ["sh", str(repo_root / "scripts" / "install-man.sh"), "--prefix", ""],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 2
