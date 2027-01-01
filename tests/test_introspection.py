"""Unit tests for SQLite schema introspection, PRAGMA helpers, and paging."""

from __future__ import annotations

from tabula.db.connection import SQLiteConnection
from tabula.db.introspection import SchemaIntrospector
from tabula.db.repository import SQLiteRepository, StatementKind, classify_sql


def _build_sample_connection() -> SQLiteConnection:
    conn = SQLiteConnection(":memory:")
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute(
        """
        CREATE TABLE parents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT NOT NULL UNIQUE
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE children (
            id INTEGER PRIMARY KEY,
            parent_id INTEGER NOT NULL,
            label TEXT DEFAULT 'untitled',
            FOREIGN KEY (parent_id) REFERENCES parents(id) ON DELETE CASCADE
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE kv_no_rowid (
            k TEXT PRIMARY KEY,
            v TEXT
        ) WITHOUT ROWID
        """
    )
    conn.execute("CREATE TABLE log_no_pk (msg TEXT)")
    conn.execute("CREATE INDEX idx_children_parent ON children(parent_id)")
    conn.execute(
        """
        CREATE VIEW v_parent_children AS
        SELECT p.code, c.label FROM parents p LEFT JOIN children c ON c.parent_id = p.id
        """
    )
    conn.execute(
        """
        CREATE TRIGGER trg_after_child AFTER INSERT ON children
        BEGIN
            INSERT INTO log_no_pk (msg) VALUES ('inserted');
        END
        """
    )
    conn.execute("INSERT INTO parents (code) VALUES ('P1'), ('P2')")
    conn.execute("INSERT INTO children (id, parent_id, label) VALUES (10, 1, 'C1'), (11, 1, 'C2')")
    conn.execute("INSERT INTO kv_no_rowid (k, v) VALUES ('a', '1')")
    return conn


def test_schema_tree_categorizes_objects_and_excludes_internal_by_default() -> None:
    conn = _build_sample_connection()
    try:
        introspector = SchemaIntrospector(conn)
        tree = introspector.load_schema_tree(include_internal=False)

        table_names = [t.name for t in tree.tables]
        assert "parents" in table_names
        assert "children" in table_names
        assert "sqlite_sequence" not in table_names

        assert [v.name for v in tree.views] == ["v_parent_children"]
        assert [i.name for i in tree.indexes] == ["idx_children_parent"]
        assert [t.name for t in tree.triggers] == ["trg_after_child"]

        tree_with_internal = introspector.load_schema_tree(include_internal=True)
        assert any(t.name == "sqlite_sequence" for t in tree_with_internal.tables)
    finally:
        conn.close()


def test_table_details_reads_columns_fks_indexes_triggers_and_rowid() -> None:
    conn = _build_sample_connection()
    try:
        introspector = SchemaIntrospector(conn)
        details = introspector.get_table_details("children")

        assert details.primary_key_columns == ("id",)
        assert details.row_count == 2
        assert details.has_rowid is True
        assert details.is_editable is True
        assert len(details.foreign_keys) == 1
        assert details.foreign_keys[0].ref_table == "parents"
        assert details.foreign_keys[0].on_delete == "CASCADE"
        assert any(idx.name == "idx_children_parent" for idx in details.indexes)
        assert any(tr.name == "trg_after_child" for tr in details.triggers)
        assert "CREATE TABLE children" in details.ddl

        no_rowid = introspector.get_table_details("kv_no_rowid")
        assert no_rowid.has_rowid is False
        assert no_rowid.primary_key_columns == ("k",)
        assert no_rowid.is_editable is True

        view_details = introspector.get_table_details("v_parent_children")
        assert view_details.obj_type == "view"
        assert view_details.is_editable is False

        assert introspector.run_integrity_check() == ["ok"]
    finally:
        conn.close()


def test_repository_paging_sorting_filtering_and_rowid_keys() -> None:
    conn = _build_sample_connection()
    repo = SQLiteRepository(conn)
    try:
        page = repo.fetch_table_page("children", limit=1, offset=0, order_by="id", order_desc=True)
        assert page.total_rows == 2
        assert len(page.rows) == 1
        assert page.rows[0][0] == 11
        assert page.row_keys[0] is not None
        assert page.row_keys[0].uses_rowid is False
        assert page.row_keys[0].key_columns == (("id", 11),)

        filtered = repo.fetch_table_page("children", where_clause="label = 'C1'")
        assert filtered.total_rows == 1
        assert filtered.rows[0][2] == "C1"

        # Table without explicit PK falls back to _rowid_ keys
        log_page = repo.fetch_table_page("log_no_pk")
        assert log_page.is_editable is True
        assert len(log_page.rows) == 2
        assert log_page.row_keys[0] is not None
        assert log_page.row_keys[0].uses_rowid is True
    finally:
        repo.close()


def test_classify_sql_handles_comments_and_categories() -> None:
    assert classify_sql("  -- comment\nSELECT 1") == StatementKind.READ
    assert classify_sql("/* block */ WITH x AS (SELECT 1) SELECT * FROM x") == StatementKind.READ
    assert classify_sql("INSERT INTO a VALUES (1)") == StatementKind.WRITE
    assert classify_sql("CREATE TABLE x (id INT)") == StatementKind.DDL
    assert classify_sql("PRAGMA table_info(a)") == StatementKind.PRAGMA
    assert classify_sql("BEGIN IMMEDIATE") == StatementKind.TRANSACTION
    assert classify_sql("   ") == StatementKind.UNKNOWN
