"""Tests for Export/DML strategies and headless TabulaApp rendering & flows."""

from __future__ import annotations

import curses
import json
import tomllib
from pathlib import Path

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
from tabula.ui.widgets.modal import ConfirmModal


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


def test_quit_confirmation_dialog_clean_and_staged() -> None:
    conn = SQLiteConnection(":memory:")
    seed_demo_database(conn)
    repo = SQLiteRepository(conn)
    app = TabulaApp(AppConfig(ascii_borders=False, monochrome=True), repository=repo)
    win = MemoryWindow(height=30, width=110)
    renderer = SafeRenderer(win, Theme(monochrome=True))

    try:
        # 1. Press 'q' with clean state -> opens ConfirmModal with focus safely on [ No (n) ]!
        app.handle_key(ord("q"))
        assert app.state.running is True
        assert isinstance(app.active_modal, ConfirmModal)
        assert app.active_modal.is_danger is False
        assert app.active_modal.selected_yes is False
        app.render_frame(renderer)
        rendered = win.render_text()
        assert "Quit Tabula" in rendered
        assert "[ Yes (y) ]" in rendered
        assert "[ No (n) ]" in rendered

        # Pressing Enter immediately picks default [ No (n) ] -> stays open!
        app.handle_key(13)
        assert app.active_modal is None
        assert app.state.running is True

        # 2. Press 'q', move Left to [ Yes (y) ] -> Enter confirms exit (test cancel first with n)
        app.handle_key(ord("q"))
        assert isinstance(app.active_modal, ConfirmModal)
        app.handle_key(ord("n"))
        assert app.active_modal is None
        assert app.state.running is True

        # 3. Unsaved SQL tab triggers WARNING danger modal even when DB staging is empty
        app.handle_key(ord("2"))
        app.handle_key(ord("S"))
        assert app.state.active_sql_tab.dirty is True
        app.handle_key(17)  # Ctrl+Q
        assert isinstance(app.active_modal, ConfirmModal)
        assert app.active_modal.is_danger is True
        assert app.active_modal.selected_yes is False
        app.render_frame(renderer)
        assert "unsaved SQL editor tab" in win.render_text()
        app.handle_key(27)  # Esc cancels

        # Closing a dirty SQL tab via Ctrl+W also asks confirmation defaulting to No
        app.handle_key(23)  # Ctrl+W
        assert isinstance(app.active_modal, ConfirmModal)
        assert app.active_modal.is_danger is True
        assert app.active_modal.selected_yes is False
        app.handle_key(13)  # Enter -> default No, keeps tab!
        assert app.state.active_sql_tab.dirty is True

        # 4. Uncommitted DB staging + dirty SQL tab -> warns about BOTH and never bypasses even on :qa!
        app.handle_key(27)  # Esc -> SQL NAV
        app.handle_key(ord("3"))
        app.handle_key(ord("a"))
        assert app.state.staging.total_changes == 1
        app.handle_key(ord("q"))
        assert isinstance(app.active_modal, ConfirmModal)
        assert app.active_modal.is_danger is True
        assert app.active_modal.selected_yes is False
        app.render_frame(renderer)
        warn_text = win.render_text()
        assert "uncommitted database change" in warn_text
        assert "unsaved SQL editor tab" in warn_text

        # Click [ No (n) ] via mouse cancels exit
        no_rect = app.active_modal._no_rect
        assert no_rect is not None
        app.handle_mouse(no_rect.y, no_rect.x + 2, curses.BUTTON1_CLICKED)
        assert app.active_modal is None
        assert app.state.running is True

        # Even Vim :qa! NEVER bypasses unsaved-changes warning!
        app.toggle_editor_mode("vim", persist=False)
        app.handle_key(ord("2"))
        for ch in ":qa!":
            app.handle_key(ord(ch))
        app.handle_key(13)
        assert app.state.running is True
        assert isinstance(app.active_modal, ConfirmModal)
        assert app.active_modal.is_danger is True
        assert app.active_modal.selected_yes is False

        # Navigate Left to [ Yes (y) ] and press Enter -> exits cleanly
        app.handle_key(curses.KEY_LEFT)
        assert app.active_modal.selected_yes is True
        app.handle_key(13)
        assert app.active_modal is None
        assert app.state.running is False
    finally:
        app.close()
