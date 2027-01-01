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


def test_btop_separate_rounded_cards_and_border_pills_render(tmp_path: Path) -> None:
    app = _make_demo_app(tmp_path)
    win = MemoryWindow(height=30, width=110)
    renderer = SafeRenderer(win, app.theme, ascii_borders=False)
    try:
        # Verify switching tables in Schema loads the newly selected table into Grid
        users_obj = app.state.schema_tree.find_object("users", "table")
        assert users_obj is not None
        app.select_schema_object(users_obj)
        assert app.state.grid.source_table == "users"
        assert "username" in app.state.grid.columns

        app.render_frame(renderer)
        screen = win.render_text()
        for token in ("╭", "╮", "╰", "╯", "┐1 schema┌", "┐2 sql┌", "┐3 grid┌", "┐users┌", "┘", "└", "▸"):
            assert token in screen, f"Expected btop token {token!r} in rendered frame"
    finally:
        app.close()


def test_themes_catalog_and_persistent_config(tmp_path: Path) -> None:
    palettes = list_themes()
    assert len(palettes) >= 23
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

        # 5. Ctrl+Space completes SQL keywords & clauses (SELECT, FROM, WHERE, ORDER BY, GROUP BY, LIMIT, JOIN)
        tab.set_text("sel")
        tab.cursor_row, tab.cursor_col = 0, 3
        app.handle_key(KEY_CTRL_SPACE)
        assert tab.lines[0] == "SELECT"

        tab.set_text("SELECT * fr")
        tab.cursor_row, tab.cursor_col = 0, len(tab.lines[0])
        app.handle_key(KEY_CTRL_SPACE)
        assert tab.lines[0] == "SELECT * FROM"

        tab.set_text("SELECT * FROM users wh")
        tab.cursor_row, tab.cursor_col = 0, len(tab.lines[0])
        app.handle_key(KEY_CTRL_SPACE)
        assert app.sql_widget.autocomplete.active is True
        assert app.sql_widget.autocomplete.filtered[0][0] == "WHERE"
        app.handle_key(13)  # Enter accepts WHERE
        assert tab.lines[0] == "SELECT * FROM users WHERE"

        tab.set_text("SELECT * FROM users wher")
        tab.cursor_row, tab.cursor_col = 0, len(tab.lines[0])
        app.handle_key(KEY_CTRL_SPACE)
        assert tab.lines[0] == "SELECT * FROM users WHERE"

        tab.set_text("SELECT * FROM users ord")
        tab.cursor_row, tab.cursor_col = 0, len(tab.lines[0])
        app.handle_key(KEY_CTRL_SPACE)
        assert tab.lines[0] == "SELECT * FROM users ORDER BY"

        tab.set_text("SELECT * FROM users ")
        tab.cursor_row, tab.cursor_col = 0, len(tab.lines[0])
        app.handle_key(KEY_CTRL_SPACE)
        assert app.sql_widget.autocomplete.active is True
        top_clauses = [name for name, _ in app.sql_widget.autocomplete.filtered[:5]]
        assert "WHERE" in top_clauses and "ORDER BY" in top_clauses and "GROUP BY" in top_clauses
        app.handle_key(27)

        tab.set_text("SELECT * FROM users ORDER b")
        tab.cursor_row, tab.cursor_col = 0, len(tab.lines[0])
        app.handle_key(KEY_CTRL_SPACE)
        assert tab.lines[0] == "SELECT * FROM users ORDER BY"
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


def test_grid_commit_pill_and_navigable_vertical_record_modal(tmp_path: Path) -> None:
    app = _make_demo_app(tmp_path)
    win = MemoryWindow(height=30, width=120)
    renderer = SafeRenderer(win, app.theme, ascii_borders=False)
    try:
        users = app.state.schema_tree.find_object("users", "table")
        assert users is not None
        app.select_schema_object(users)
        app.handle_key(ord("3"))  # Focus Grid

        # Bottom border of editable Grid must display the `c commit` pill
        app.render_frame(renderer)
        screen = win.render_text()
        assert "┘c commit└" in screen

        # Stage a new row -> pill updates to `c commit(1)`
        app.handle_key(ord("a"))
        app.render_frame(renderer)
        assert "┘c commit(1)└" in win.render_text()
        app.handle_key(ord("u"))  # undo staged row
        app.handle_key(ord("g"))  # jump back to row 0 ('ada')

        # Press 'v' to open navigable vertical-bar RecordDetailModal
        app.handle_key(ord("v"))
        assert app.active_modal is not None
        app.render_frame(renderer)
        modal_screen = win.render_text()
        assert "Field" in modal_screen and "Value" in modal_screen
        assert "│" in modal_screen and "┼" in modal_screen and "┴" in modal_screen
        assert " : " not in modal_screen

        # Navigate fields with cursor (Down twice -> moves from id to email)
        from tabula.ui.widgets.modal import RecordDetailModal

        assert isinstance(app.active_modal, RecordDetailModal)
        assert app.active_modal.selected_field_index == 0
        app.handle_key(curses.KEY_DOWN)
        app.handle_key(curses.KEY_DOWN)
        assert app.active_modal.selected_field_index == 2
        assert app.active_modal.selected_field is not None
        assert app.active_modal.selected_field[0] == "email"

        # Copy focused field value with 'y'
        app.handle_key(ord("y"))
        assert app.active_modal is None
        assert app.state.clipboard == "ada@tabula.dev"

        # Re-open, navigate to 'username', press 'e' -> opens Cell Editor on 'username'
        app.handle_key(ord("v"))
        app.handle_key(curses.KEY_DOWN)
        app.handle_key(ord("e"))
        assert app.active_modal is not None
        assert "Edit Cell: users.username" in app.active_modal.title
        app.handle_key(27)
    finally:
        app.close()


def test_mouse_left_click_across_cards_records_pills_and_modals(tmp_path: Path) -> None:
    app = _make_demo_app(tmp_path)
    win = MemoryWindow(height=30, width=120)
    renderer = SafeRenderer(win, app.theme, ascii_borders=False)
    try:
        app.render_frame(renderer)

        # 1. Click 'users' row in Schema Tree -> focuses Schema and loads 'users' into Grid
        users_idx = next(
            i for i, r in enumerate(app.schema_widget._rows) if not r.is_category and r.label == "users"
        )
        assert app.schema_widget._last_inner is not None
        click_y = app.schema_widget._last_inner.y + users_idx
        click_x = app.schema_widget._last_inner.x + 4
        app.handle_mouse(click_y, click_x, curses.BUTTON1_CLICKED)
        assert app.state.active_panel == PanelId.SCHEMA
        assert app.state.grid.source_table == "users"

        # Re-render after loading users so Grid hitboxes reflect users columns/rows
        app.render_frame(renderer)

        # 2. Click row 2, column 'email' inside Data Grid -> focuses Grid and moves cursor to (1, 2)
        assert app.grid_widget._last_inner is not None
        email_span = next(s for s in app.grid_widget._last_col_spans if s[0] == 2)
        grid_row2_y = app.grid_widget._last_inner.y + 1 + 1  # header + row index 1
        app.handle_mouse(grid_row2_y, email_span[1] + 1, curses.BUTTON1_CLICKED)
        assert app.state.active_panel == PanelId.GRID
        assert app.state.grid.cursor_row == 1
        assert app.state.grid.cursor_col == 2

        # 3. Click column header 'username' -> sorts Grid by username ASC
        uname_span = next(s for s in app.grid_widget._last_col_spans if s[0] == 1)
        app.handle_mouse(app.grid_widget._last_inner.y, uname_span[1] + 1, curses.BUTTON1_CLICKED)
        assert app.state.grid.sort_col == "username"
        assert app.state.grid.sort_desc is False

        # 4. Click '4inspector' top pill -> switches top-right card to Inspector
        insp_pill = next(
            p for p in app._last_pill_hitboxes if p[3] == "4" and p[4].strip() == "inspector"
        )
        app.handle_mouse(insp_pill[0], insp_pill[1] + 2, curses.BUTTON1_CLICKED)
        assert app.state.active_panel == PanelId.INSPECTOR

        # Render Inspector and click 'DDL' subtab
        app.render_frame(renderer)
        from tabula.core.state import InspectorTab

        ddl_span = next(s for s in app.inspector_widget._last_subtab_spans if s[0] == InspectorTab.DDL)
        app.handle_mouse(app.inspector_widget._last_subtab_y, ddl_span[1] + 1, curses.BUTTON1_CLICKED)
        assert app.state.inspector_tab == InspectorTab.DDL

        # 5. Click '2sql' top pill -> focuses SQL editor in EDIT mode, then click inside code area
        sql_pill = next(p for p in app._last_pill_hitboxes if p[3] == "2" and p[4].strip() == "sql")
        app.handle_mouse(sql_pill[0], sql_pill[1] + 2, curses.BUTTON1_CLICKED)
        assert app.state.active_panel == PanelId.SQL
        assert app.state.sql_insert_mode is True
        app.state.active_sql_tab.set_text("SELECT id, username\nFROM users")
        app.render_frame(renderer)
        assert app.sql_widget._last_inner is not None
        code_y = app.sql_widget._last_inner.y + 2  # row 1 ("FROM users")
        code_x = app.sql_widget._last_inner.x + 4 + 5  # gutter(4) + col 5
        app.handle_mouse(code_y, code_x, curses.BUTTON1_CLICKED)
        assert app.state.active_sql_tab.cursor_row == 1
        assert app.state.active_sql_tab.cursor_col == 5

        # 6. Click 'v info' pill on Grid bottom border -> opens RecordDetailModal, click field 3, click outside to close
        v_pill = next(p for p in app._last_pill_hitboxes if p[3] == "v" and p[4].strip() == "info")
        app.handle_mouse(v_pill[0], v_pill[1] + 1, curses.BUTTON1_CLICKED)
        assert app.active_modal is not None
        app.render_frame(renderer)
        from tabula.ui.widgets.modal import RecordDetailModal

        assert isinstance(app.active_modal, RecordDetailModal)
        assert app.active_modal._last_body_rect is not None
        app.handle_mouse(
            app.active_modal._last_body_rect.y + 3,
            app.active_modal._last_body_rect.x + 4,
            curses.BUTTON1_CLICKED,
        )
        assert app.active_modal.selected_field_index == 3
        # Click outside modal (0, 0) -> closes modal cleanly
        app.handle_mouse(0, 0, curses.BUTTON1_CLICKED)
        assert app.active_modal is None

        # 7. Click Theme badge on top status bar -> opens ThemePickerModal
        assert app.top_bar._theme_span is not None
        ty, tx1, _ = app.top_bar._theme_span
        app.handle_mouse(ty, tx1 + 1, curses.BUTTON1_CLICKED)
        assert app.active_modal is not None
        assert "Theme" in app.active_modal.title
        app.handle_key(27)
    finally:
        app.close()


def test_grid_on_the_fly_edit_after_sql_select_and_f2_and_double_click(tmp_path: Path) -> None:
    app = _make_demo_app(tmp_path)
    win = MemoryWindow(height=30, width=120)
    renderer = SafeRenderer(win, app.theme, ascii_borders=False)
    try:
        # Also create a PK-less table to verify `SELECT * FROM pk_less` is editable via _rowid_
        app.repository.execute_sql("CREATE TABLE logs (msg TEXT)")
        app.repository.execute_sql("INSERT INTO logs (msg) VALUES ('init')")
        app.refresh_schema()

        # 1. Run `SELECT id, username, role FROM users WHERE active = 1` in SQL Editor
        app.handle_key(ord("2"))
        app.state.active_sql_tab.set_text("SELECT id, username, role FROM users WHERE active = 1")
        app.handle_key(KEY_CTRL_ENTER)
        assert app.state.grid.source_table == "users"
        assert app.state.grid.is_editable is True

        # Switch to Grid [3] via Alt+3, move to 'username' col, press F2 -> opens Edit Cell!
        app.handle_key(KEY_ALT_3)
        app.handle_key(curses.KEY_RIGHT)
        app.handle_key(curses.KEY_F2)
        assert app.active_modal is not None
        assert "Edit Cell: users.username" in app.active_modal.title
        app.handle_key(27)

        # Software double-click (two fast single clicks on same cell) opens Edit Cell!
        app.render_frame(renderer)
        assert app.grid_widget._last_inner is not None
        uname_span = next(s for s in app.grid_widget._last_col_spans if s[0] == 1)
        row0_y = app.grid_widget._last_inner.y + 1
        app.handle_mouse(row0_y, uname_span[1] + 1, curses.BUTTON1_CLICKED)
        assert app.active_modal is None
        app.handle_mouse(row0_y, uname_span[1] + 1, curses.BUTTON1_CLICKED)
        assert app.active_modal is not None
        assert "Edit Cell: users.username" in app.active_modal.title
        app.handle_key(27)

        # 2. `SELECT * FROM logs` (PK-less table) -> editable via hidden _rowid_
        app.handle_key(ord("2"))
        app.state.active_sql_tab.set_text("SELECT * FROM logs")
        app.handle_key(KEY_CTRL_ENTER)
        assert app.state.grid.source_table == "logs"
        assert app.state.grid.is_editable is True
        assert app.state.grid.columns == ("msg",)
        app.handle_key(KEY_ALT_3)
        app.handle_key(ord("e"))
        assert app.active_modal is not None
        assert "Edit Cell: logs.msg" in app.active_modal.title
        app.handle_key(27)

        # 3. JOIN query -> safely read-only; pressing 'e' warns instead of silently opening Record Viewer
        app.handle_key(ord("2"))
        app.state.active_sql_tab.set_text(
            "SELECT u.username, p.name FROM users u JOIN projects p ON p.owner_id = u.id"
        )
        app.handle_key(KEY_CTRL_ENTER)
        assert app.state.grid.is_editable is False
        app.handle_key(KEY_ALT_3)
        app.handle_key(ord("e"))
        assert app.active_modal is None
        assert "read-only" in app.state.status_message.lower()
    finally:
        app.close()
