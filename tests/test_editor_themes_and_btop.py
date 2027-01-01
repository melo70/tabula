"""Tests for btop junctions, Notepad++ SQL editor, Ctrl+Space, Ctrl+L, Ctrl+Enter, grid highlight, and 13 themes."""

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
    KEY_ALT_3,
    KEY_ALT_DOWN,
    KEY_ALT_U,
    KEY_ALT_UP,
    KEY_CTRL_ENTER,
    KEY_CTRL_RIGHT,
    KEY_CTRL_SPACE,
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


def test_sql_ctrl_space_tables_and_fields_autocomplete(tmp_path: Path) -> None:
    app = _make_demo_app(tmp_path)
    try:
        # Pressing '2' immediately focuses SQL editor in EDIT mode (Notepad++ feel!)
        app.handle_key(ord("2"))
        assert app.state.active_panel == PanelId.SQL
        assert app.state.sql_insert_mode is True

        tab = app.state.active_sql_tab

        # 1. Ctrl+Space after "FROM " suggests tables & views
        tab.set_text("SELECT * FROM ")
        tab.cursor_row = 0
        tab.cursor_col = len(tab.lines[0])
        app.handle_key(0)  # Ctrl+Space (NUL)
        assert app.sql_widget.autocomplete.active is True
        suggested_names = [name for name, _ in app.sql_widget.autocomplete.filtered]
        assert "users" in suggested_names
        assert "projects" in suggested_names
        assert "open_tasks_view" in suggested_names

        # Live-typing "us" filters down and Enter inserts "users"
        app.handle_key(ord("u"))
        app.handle_key(ord("s"))
        assert app.sql_widget.autocomplete.filtered[0][0] == "users"
        app.handle_key(13)  # Enter accepts completion
        assert app.sql_widget.autocomplete.active is False
        assert tab.lines[0] == "SELECT * FROM users"

        # 2. Ctrl+Space (synthetic CSI-u code) after "FROM pr" completes unambiguous "projects" immediately
        tab.set_text("SELECT * FROM pr")
        tab.cursor_row = 0
        tab.cursor_col = len(tab.lines[0])
        app.handle_key(KEY_CTRL_SPACE)
        assert app.sql_widget.autocomplete.active is False
        assert tab.lines[0] == "SELECT * FROM projects"

        # 3. Ctrl+Space after "SELECT " offers both fields AND tables/views
        tab.set_text("SELECT ")
        tab.cursor_row = 0
        tab.cursor_col = len("SELECT ")
        app.handle_key(0)
        assert app.sql_widget.autocomplete.active is True
        all_names = {name for name, _ in app.sql_widget.autocomplete.filtered}
        assert "id" in all_names
        assert "users" in all_names
        app.handle_key(27)  # Esc closes popup

        # 4. Ctrl+Space after "u." resolves ONLY columns of aliased table 'users'
        tab.set_text("SELECT u. FROM users u")
        tab.cursor_row = 0
        tab.cursor_col = len("SELECT u.")
        app.handle_key(0)
        assert app.sql_widget.autocomplete.active is True
        col_names = [name for name, _ in app.sql_widget.autocomplete.filtered]
        assert "username" in col_names and "email" in col_names
        assert "projects" not in col_names
        app.handle_key(27)
    finally:
        app.close()


def test_sql_ctrl_l_field_resolver_star_expansion_and_ctrl_enter(tmp_path: Path) -> None:
    app = _make_demo_app(tmp_path)
    try:
        app.handle_key(ord("2"))  # Immediate edit mode
        tab = app.state.active_sql_tab

        # 1. Ctrl+L on `*` expands `*` into explicit columns of `users`!
        tab.set_text("SELECT * FROM users")
        tab.cursor_row = 0
        tab.cursor_col = len("SELECT *")
        app.handle_key(12)  # Ctrl+L
        assert tab.lines[0] == "SELECT id, username, email, role, active FROM users"

        # 2. Ctrl+L on `u.em` completes unambiguously to `u.email`
        tab.set_text("SELECT u.em FROM users u")
        tab.cursor_row = 0
        tab.cursor_col = len("SELECT u.em")
        app.handle_key(12)
        assert tab.lines[0] == "SELECT u.email FROM users u"

        # 3. Ctrl+L when cursor is right on table name `FROM users|` still opens `users` fields
        tab.set_text("SELECT * FROM users")
        tab.cursor_row = 0
        tab.cursor_col = len(tab.lines[0])
        app.handle_key(12)
        assert app.sql_widget.autocomplete.active is True
        assert any(name == "username" for name, _ in app.sql_widget.autocomplete.filtered)
        app.handle_key(27)

        # 4. Enter (13) inserts newline, Ctrl+Enter executes SQL -> populates Grid
        tab.set_text("SELECT username, role FROM users ORDER BY id")
        tab.cursor_row = 0
        tab.cursor_col = len(tab.lines[0])
        app.handle_key(13)
        assert len(tab.lines) == 2

        app.handle_key(KEY_CTRL_ENTER)
        assert app.state.grid.columns == ("username", "role")
        assert len(app.state.grid.rows) == 3
        assert app.state.grid.rows[0][0] == "ada"

        # Alt+3 jumps straight from SQL EDIT mode to Grid [3] without pressing Esc!
        app.handle_key(KEY_ALT_3)
        assert app.state.active_panel == PanelId.GRID
        app.handle_key(curses.KEY_DOWN)
        assert app.state.grid.cursor_row == 1
        app.handle_key(ord("v"))
        assert app.active_modal is not None
        assert "Record #2" in app.active_modal.title
        app.handle_key(27)
    finally:
        app.close()


def test_sql_notepad_plus_plus_editing_features(tmp_path: Path) -> None:
    app = _make_demo_app(tmp_path)
    try:
        app.handle_key(ord("2"))  # Immediate edit mode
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

        # Shift+Right selection + Ctrl+U lowercase + Alt+U uppercase + Ctrl+C/V + Ctrl+Z/Y
        tab.cursor_row = 0
        tab.cursor_col = 0
        for _ in range(6):
            app.handle_key(KEY_SHIFT_RIGHT)
        assert tab.selected_text() == "SELECT"
        app.handle_key(21)  # Ctrl+U -> lowercase
        assert tab.lines[0].startswith("select")
        app.handle_key(KEY_ALT_U)  # Alt+U -> UPPERCASE
        assert tab.lines[0].startswith("SELECT")

        app.handle_key(3)  # Ctrl+C
        assert app.state.clipboard == "SELECT"
        app.handle_key(KEY_CTRL_RIGHT)
        assert tab.selection_range() is None

        before_undo = list(tab.lines)
        app.handle_key(22)  # Ctrl+V paste
        assert tab.lines != before_undo
        app.handle_key(26)  # Ctrl+Z undo
        assert tab.lines == before_undo
        app.handle_key(25)  # Ctrl+Y redo
        assert tab.lines != before_undo

        # Find & Replace All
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

        # Save SQL file via Ctrl+S modal
        sql_file = tmp_path / "saved_query.sql"
        app.handle_key(19)
        assert app.active_modal is not None
        for _ in range(30):
            app.handle_key(curses.KEY_BACKSPACE)
        for ch in str(sql_file):
            app.handle_key(ord(ch))
        app.handle_key(13)
        assert sql_file.exists()
        assert "line3" in sql_file.read_text(encoding="utf-8")
    finally:
        app.close()
