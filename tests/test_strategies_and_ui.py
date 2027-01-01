"""Tests for Export/DML strategies and headless TabulaApp rendering & flows."""

from __future__ import annotations

import json

from pathlib import Path
import tomllib

from tabula import __version__
from tabula.__main__ import seed_demo_database
from tabula.app import TabulaApp
from tabula.config import AppConfig
from tabula.core.state import PanelId
from tabula.db.connection import SQLiteConnection
from tabula.db.repository import SQLiteRepository
from tabula.patterns.strategy import (
    ExportStrategyRegistry,
    InlineLiteralSqlDmlStrategy,
    ParameterizedSqlDmlStrategy,
)
from tabula.ui.renderer import MemoryWindow, SafeRenderer
from tabula.ui.theme import Theme


def test_export_strategies_csv_tsv_json_sql() -> None:
    reg = ExportStrategyRegistry()
    cols = ("id", "name", "note")
    rows = [
        (1, "Ada", None),
        (2, "O'Connor", "line"),
    ]

    csv_out = reg.get("CSV").export(cols, rows)
    assert csv_out.splitlines() == ["id,name,note", "1,Ada,", "2,O'Connor,line"]

    tsv_out = reg.get("TSV").export(cols, rows)
    assert tsv_out.splitlines()[1] == "1\tAda\t"

    json_out = reg.get("JSON").export(cols, rows)
    parsed = json.loads(json_out)
    assert parsed == [
        {"id": 1, "name": "Ada", "note": None},
        {"id": 2, "name": "O'Connor", "note": "line"},
    ]

    sql_out = reg.get("SQL").export(cols, rows, table_name="users")
    assert 'INSERT INTO "users" ("id", "name", "note") VALUES (1, \'Ada\', NULL);' in sql_out
    assert "O''Connor" in sql_out


def test_headless_app_render_and_staging_commit_flow() -> None:
    conn = SQLiteConnection(":memory:")
    seed_demo_database(conn)
    repo = SQLiteRepository(conn)
    app = TabulaApp(AppConfig(ascii_borders=True, monochrome=True), repository=repo)
    win = MemoryWindow(height=30, width=110)
    renderer = SafeRenderer(win, Theme(monochrome=True), ascii_borders=True)

    try:
        # Initial render should show btop cards (schema, sql, grid) and status bar without errors
        app.render_frame(renderer)
        screen = win.render_text()
        assert "1 schema" in screen
        assert "2 sql" in screen
        assert "3 grid" in screen
        assert f"TABULA v{__version__}" in screen

        pyproject = tomllib.loads(
            (Path(__file__).resolve().parent.parent / "pyproject.toml").read_text(encoding="utf-8")
        )
        assert pyproject["project"]["version"] == __version__

        # Switch to Inspector [4] and zoom
        app.handle_key(ord("4"))
        assert app.state.active_panel == PanelId.INSPECTOR
        app.handle_key(ord("z"))
        assert app.state.zoomed_panel == PanelId.INSPECTOR
        app.render_frame(renderer)
        assert "zoom" in win.render_text()
        app.handle_key(ord("z"))

        # Switch to Grid [3], stage a new row, open commit preview, cancel, then rollback
        app.handle_key(ord("3"))
        app.handle_key(ord("a"))
        assert app.state.staging.total_changes == 1
        app.render_frame(renderer)
        assert "[+]" in win.render_text()

        # Open commit preview modal and render it
        app.handle_key(ord("c"))
        assert app.active_modal is not None
        app.render_frame(renderer)
        assert "Commit Preview" in win.render_text()

        # Check DML preview strategies produce scripts
        preview = app.state.staging.build_commit_preview()
        assert "BEGIN IMMEDIATE;" in ParameterizedSqlDmlStrategy().render_script(preview.statements)
        assert "BEGIN IMMEDIATE;" in InlineLiteralSqlDmlStrategy().render_script(preview.statements)

        # Cancel modal with Esc, then undo staged insert
        app.handle_key(27)
        assert app.active_modal is None
        app.handle_key(ord("u"))
        assert app.state.staging.is_empty

        # Render tiny terminal gracefully
        tiny_win = MemoryWindow(height=10, width=30)
        tiny_renderer = SafeRenderer(tiny_win, Theme(monochrome=True), ascii_borders=True)
        app.render_frame(tiny_renderer)
        assert "too small" in tiny_win.render_text().lower()
    finally:
        app.close()
