"""Tests for btop junctions, Notepad++ SQL editor, Ctrl+L autocomplete, Ctrl+Enter, grid highlight, and 13 themes."""

from __future__ import annotations

import curses
from pathlib import Path

from tabula.__main__ import seed_demo_database
from tabula.app import TabulaApp
from tabula.config import AppConfig, ConfigStore, UserPreferences
from tabula.core.state import PanelId
from tabula.db.connection import SQLiteConnection
from tabula.db.repository import SQLiteRepository
from tabula.ui.keymap import (
    KEY_ALT_DOWN,
    KEY_ALT_UP,
    KEY_CTRL_ENTER,
    KEY_CTRL_RIGHT,
    KEY_SHIFT_RIGHT,
)
from tabula.ui.renderer import MemoryWindow, SafeRenderer
from tabula.ui.theme import THEMES, list_themes


def _make_demo_app(tmp_path: Path) -> TabulaApp:
    conn = SQLiteConnection(":memory:")
    seed_demo_database(conn)
    repo = SQLiteRepository(conn)
    cfg = AppConfig(
        theme="btop_dark",
        ascii_borders=False,
        monochrome=False,
        config_path=tmp_path / "config.json",
    )
    return TabulaApp(cfg, repository=repo)


def test_btop_rounded_corners_and_closed_junctions_render(tmp_path: Path) -> None:
    app = _make_demo_app(tmp_path)
    win = MemoryWindow(height=30, width=110)
    renderer = SafeRenderer(win, app.theme, ascii_borders=False)
    try:
        app.render_frame(renderer)
        screen = win.render_text()
        for glyph in ("╭", "╮", "╰", "╯", "┬", "┴", "├", "┤", "┼", "▸"):
            assert glyph in screen, f"Expected btop glyph {glyph!r} in rendered frame"
    finally:
        app.close()


def test_themes_catalog_and_persistent_config(tmp_path: Path) -> None:
    palettes = list_themes()
    assert len(palettes) >= 10
    assert len(THEMES) == len(palettes)

    cfg_path = tmp_path / "tabula" / "config.json"
    store = ConfigStore(cfg_path)
    assert store.load().theme == "btop_dark"

    store.save(UserPreferences(theme="dracula", page_size=75))
    loaded = store.load()
    assert loaded.theme == "dracula"
    assert loaded.page_size == 75

    # Drive ThemePickerModal interactively (T -> Down -> Enter saves to config.json)
    app = _make_demo_app(tmp_path)
    try:
        app.handle_key(ord("T"))
        assert app.active_modal is not None
        assert "Theme" in app.active_modal.title

        # Move down to 'dracula' (live preview)
        app.handle_key(curses.KEY_DOWN)
        assert app.theme.name == palettes[1].key

        # Esc reverts to original theme without saving
        app.handle_key(27)
        assert app.active_modal is None
        assert app.theme.name == "btop_dark"

        # Open again, move down twice, press Enter -> persists to disk
        app.handle_key(ord("T"))
        app.handle_key(curses.KEY_DOWN)
        app.handle_key(curses.KEY_DOWN)
        expected_key = palettes[2].key
        app.handle_key(13)
        assert app.theme.name == expected_key
        assert ConfigStore(tmp_path / "config.json").load().theme == expected_key
    finally:
        app.close()


def test_sql_ctrl_l_autocomplete_and_ctrl_enter_execution(tmp_path: Path) -> None:
    app = _make_demo_app(tmp_path)
    try:
        app.handle_key(ord("2"))  # Focus SQL
        app.handle_key(ord("i"))  # INSERT mode
        assert app.state.sql_insert_mode is True

        # Type "SELECT u.em FROM users u" then move cursor after "u.em" and hit Ctrl+L
        tab = app.state.active_sql_tab
        tab.set_text("SELECT u.em FROM users u")
        tab.cursor_row = 0
        tab.cursor_col = len("SELECT u.em")

        app.handle_key(12)  # Ctrl+L -> unique match 'email' completes immediately!
        assert tab.lines[0] == "SELECT u.email FROM users u"

        # Now clear buffer, open Ctrl+L popup on active table, press Ctrl+A to insert all columns
        tab.set_text("SELECT ")
        tab.cursor_row = 0
        tab.cursor_col = len("SELECT ")
        app.handle_key(12)  # Ctrl+L opens popup
        assert app.sql_widget.autocomplete.active is True
        app.handle_key(1)  # Ctrl+A inserts all columns of current table
        assert app.sql_widget.autocomplete.active is False
        assert "id" in tab.lines[0]

        # Test Enter (13) inserts newline with auto-indent, while Ctrl+Enter executes SQL
        tab.set_text("SELECT username, role FROM users ORDER BY id")
        tab.cursor_row = 0
        tab.cursor_col = len(tab.lines[0])
        app.handle_key(13)  # Regular Enter -> newline
        assert len(tab.lines) == 2

        # Execute with KEY_CTRL_ENTER -> populates Data Grid
        app.handle_key(KEY_CTRL_ENTER)
        assert app.state.grid.columns == ("username", "role")
        assert len(app.state.grid.rows) == 3
        assert app.state.grid.rows[0][0] == "ada"

        # Navigate Query Result Grid and inspect current record with 'v'
        app.handle_key(27)  # Esc -> NORMAL mode
        app.handle_key(ord("3"))  # Focus Grid
        app.handle_key(curses.KEY_DOWN)
        assert app.state.grid.cursor_row == 1
        app.handle_key(ord("v"))  # Record Viewer modal
        assert app.active_modal is not None
        assert "Record #2" in app.active_modal.title
        app.handle_key(27)
        assert app.active_modal is None
    finally:
        app.close()


def test_sql_notepad_plus_plus_editing_features(tmp_path: Path) -> None:
    app = _make_demo_app(tmp_path)
    try:
        app.handle_key(ord("2"))
        app.handle_key(ord("i"))
        tab = app.state.active_sql_tab
        tab.set_text("SELECT id\nFROM users\nWHERE active = 1")
        tab.cursor_row = 0
        tab.cursor_col = 0

        # Ctrl+D duplicates current line
        app.handle_key(4)
        assert tab.lines[0] == "SELECT id"
        assert tab.lines[1] == "SELECT id"
        assert len(tab.lines) == 4

        # Ctrl+K deletes current line
        app.handle_key(11)
        assert len(tab.lines) == 3

        # Alt+Down moves line 1 down, Alt+Up moves it back
        tab.cursor_row = 1
        app.handle_key(KEY_ALT_DOWN)
        assert tab.lines[2] == "FROM users"
        app.handle_key(KEY_ALT_UP)
        assert tab.lines[1] == "FROM users"

        # Ctrl+/ toggles SQL line comment (-- )
        app.handle_key(31)
        assert tab.lines[1].startswith("-- ")
        app.handle_key(31)
        assert tab.lines[1] == "FROM users"

        # Shift+Right selection + Ctrl+C copy + Ctrl+V paste + Ctrl+Z undo + Ctrl+Y redo
        tab.cursor_row = 0
        tab.cursor_col = 0
        for _ in range(6):
            app.handle_key(KEY_SHIFT_RIGHT)
        assert tab.selected_text() == "SELECT"
        app.handle_key(3)  # Ctrl+C
        assert app.state.clipboard == "SELECT"
        app.handle_key(KEY_CTRL_RIGHT)  # word jump clears selection
        assert tab.selection_range() is None

        # Ctrl+Z undo / Ctrl+Y redo
        before_undo = list(tab.lines)
        app.handle_key(22)  # Ctrl+V paste
        assert tab.lines != before_undo
        app.handle_key(26)  # Ctrl+Z undo
        assert tab.lines == before_undo
        app.handle_key(25)  # Ctrl+Y redo
        assert tab.lines != before_undo

        # Find & Replace All via widget API
        tab.set_text("SELECT name FROM users WHERE name = 'ada'")
        assert app.sql_widget.find_next("name", start_from_cursor=False) is True
        assert tab.selected_text() == "name"
        replaced = app.sql_widget.replace_all("name", "username")
        assert replaced == 2
        assert tab.text == "SELECT username FROM users WHERE username = 'ada'"

        # Go to line
        tab.set_text("line1\nline2\nline3")
        app.sql_widget.goto_line(3)
        assert tab.cursor_row == 2

        # Save & Open SQL file via Ctrl+S / Ctrl+O modals
        sql_file = tmp_path / "saved_query.sql"
        app.handle_key(19)  # Ctrl+S
        assert app.active_modal is not None
        # Clear default path and type sql_file
        for _ in range(30):
            app.handle_key(curses.KEY_BACKSPACE)
        for ch in str(sql_file):
            app.handle_key(ord(ch))
        app.handle_key(13)
        assert sql_file.exists()
        assert "line3" in sql_file.read_text(encoding="utf-8")
    finally:
        app.close()
