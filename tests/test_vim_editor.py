"""Comprehensive tests for Vim modal SQL editor, mode persistence, and Standard shortcuts."""

from __future__ import annotations

import curses
import sqlite3
from pathlib import Path

from tabula.__main__ import build_parser
from tabula.app import TabulaApp
from tabula.config import AppConfig, ConfigStore
from tabula.core.state import PanelId
from tabula.ui.keymap import (
    KEY_ALT_1,
    KEY_ALT_3,
    KEY_ALT_D,
    KEY_ALT_J,
    KEY_CTRL_ENTER,
    KEY_CTRL_SPACE,
)
from tabula.ui.renderer import MemoryWindow, SafeRenderer
from tabula.ui.widgets.vim_engine import VimMode


def _make_sample_db(tmp_path: Path) -> Path:
    db_file = tmp_path / "vim_test.sqlite"
    conn = sqlite3.connect(db_file)
    conn.executescript(
        """
        CREATE TABLE customers (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            city TEXT
        );
        INSERT INTO customers (name, city) VALUES
            ('Alice', 'Milano'),
            ('Bob', 'Roma'),
            ('Clara', 'Torino');
        """
    )
    conn.commit()
    conn.close()
    return db_file


def _send_keys(app: TabulaApp, seq: str) -> None:
    for ch in seq:
        app.handle_key(ord(ch))


def _render_screen(app: TabulaApp, rows: int = 34, cols: int = 120) -> list[str]:
    win = MemoryWindow(rows, cols)
    renderer = SafeRenderer(win, app.theme)
    app.render_frame(renderer)
    return win.render_text().splitlines()


def test_editor_mode_toggle_cli_flags_and_config_persistence(tmp_path: Path) -> None:
    db_file = _make_sample_db(tmp_path)
    cfg_file = tmp_path / "config.json"

    # CLI flags parse cleanly
    parser = build_parser()
    ns_vim = parser.parse_args([str(db_file), "--vim"])
    assert ns_vim.vim is True
    ns_std = parser.parse_args([str(db_file), "--editor-mode", "standard"])
    assert ns_std.editor_mode == "standard"

    app = TabulaApp(AppConfig(db_path=str(db_file), config_path=cfg_file))
    assert app.state.editor_mode == "standard"

    # Press 'V' from Schema panel -> toggles to Vim and persists to config.json
    app.handle_key(ord("V"))
    assert app.state.editor_mode == "vim"
    assert ConfigStore(cfg_file).load().editor_mode == "vim"

    # Focusing [2] SQL in Vim mode enters Vim NORMAL (not INSERT)
    app.handle_key(ord("2"))
    assert app.state.active_panel == PanelId.SQL
    assert app.sql_widget.vim.mode == VimMode.NORMAL
    assert app.state.sql_insert_mode is False

    # Render screen and verify top-right V vim pill + Vim bottom pills are drawn
    lines = _render_screen(app)
    joined = "\n".join(lines)
    assert "V vim" in joined
    assert "NORMAL" in joined
    assert "dd del" in joined
    assert "yyp dup" in joined

    # Clicking the top-right 'V vim' pill toggles back to STANDARD mode and persists
    pill = next(p for p in app._last_pill_hitboxes if p[3] == "V" and p[4].strip() == "vim")
    app.handle_mouse(pill[0], pill[1] + 1, curses.BUTTON1_CLICKED)
    assert app.state.editor_mode == "standard"
    assert app.state.sql_insert_mode is True
    assert ConfigStore(cfg_file).load().editor_mode == "standard"

    app.close()


def test_standard_mode_duplicate_delete_and_join_line_shortcuts_and_pills(tmp_path: Path) -> None:
    db_file = _make_sample_db(tmp_path)
    app = TabulaApp(
        AppConfig(db_path=str(db_file), config_path=tmp_path / "cfg.json", editor_mode="standard")
    )
    app.handle_key(ord("2"))
    tab = app.state.active_sql_tab
    tab.set_text("SELECT id, name\nFROM customers\nWHERE city = 'Roma';")
    tab.cursor_row, tab.cursor_col = 1, 2

    # Render and verify ^D dup and ^K del pills are exposed in Standard mode
    joined = "\n".join(_render_screen(app))
    assert "V std" in joined
    assert "^D dup" in joined
    assert "^K del" in joined

    # Ctrl+D duplicates current line
    app.handle_key(4)
    assert tab.lines == [
        "SELECT id, name",
        "FROM customers",
        "FROM customers",
        "WHERE city = 'Roma';",
    ]
    assert tab.cursor_row == 2

    # Alt+D (alias of Ctrl+K) deletes current line
    app.handle_key(KEY_ALT_D)
    assert tab.lines == [
        "SELECT id, name",
        "FROM customers",
        "WHERE city = 'Roma';",
    ]

    # Ctrl+K deletes current line
    app.handle_key(11)
    assert tab.lines == [
        "SELECT id, name",
        "FROM customers",
    ]

    # Alt+J joins line 0 and line 1
    tab.cursor_row, tab.cursor_col = 0, 0
    app.handle_key(KEY_ALT_J)
    assert tab.lines == ["SELECT id, name FROM customers"]

    # Clicking ^D dup and ^K del pills works via mouse too
    _render_screen(app)
    dup_pill = next(p for p in app._last_pill_hitboxes if p[3] == "^D" and p[4].strip() == "dup")
    app.handle_mouse(dup_pill[0], dup_pill[1] + 1, curses.BUTTON1_CLICKED)
    assert len(tab.lines) == 2

    del_pill = next(p for p in app._last_pill_hitboxes if p[3] == "^K" and p[4].strip() == "del")
    app.handle_mouse(del_pill[0], del_pill[1] + 1, curses.BUTTON1_CLICKED)
    assert len(tab.lines) == 1

    app.close()


def test_vim_motions_counts_find_and_matching_parens(tmp_path: Path) -> None:
    db_file = _make_sample_db(tmp_path)
    app = TabulaApp(
        AppConfig(db_path=str(db_file), config_path=tmp_path / "cfg.json", editor_mode="vim")
    )
    app.handle_key(ord("2"))
    tab = app.state.active_sql_tab
    tab.set_text(
        "SELECT (id, name)\n"
        "  FROM customers\n"
        "WHERE city = 'Milano'\n"
        "ORDER BY id DESC;"
    )
    tab.cursor_row, tab.cursor_col = 0, 0

    # Word motions: w, e, b
    _send_keys(app, "w")
    assert tab.cursor_col == 7  # '('
    _send_keys(app, "%")
    assert (tab.cursor_row, tab.cursor_col) == (0, 16)  # matching ')'
    _send_keys(app, "%")
    assert (tab.cursor_row, tab.cursor_col) == (0, 7)

    # Counts + vertical motion: 2j -> row 2
    _send_keys(app, "2j")
    assert tab.cursor_row == 2

    # 0, ^, $
    _send_keys(app, "k^")
    assert (tab.cursor_row, tab.cursor_col) == (1, 2)  # first non-blank on "  FROM customers"
    _send_keys(app, "0")
    assert tab.cursor_col == 0
    _send_keys(app, "$")
    assert tab.cursor_col == len("  FROM customers") - 1

    # gg, 1G, 3G, G
    _send_keys(app, "G")
    assert tab.cursor_row == 3
    _send_keys(app, "1G")
    assert tab.cursor_row == 0
    _send_keys(app, "3G")
    assert tab.cursor_row == 2
    _send_keys(app, "gg")
    assert tab.cursor_row == 0

    # f / ; / , char-find on line
    tab.cursor_row, tab.cursor_col = 2, 0
    _send_keys(app, "f'")
    assert tab.cursor_col == 13
    _send_keys(app, ";")
    assert tab.cursor_col == 20
    _send_keys(app, ",")
    assert tab.cursor_col == 13

    app.close()


def test_vim_insert_variants_operators_text_objects_undo_redo_and_dot(tmp_path: Path) -> None:
    db_file = _make_sample_db(tmp_path)
    app = TabulaApp(
        AppConfig(db_path=str(db_file), config_path=tmp_path / "cfg.json", editor_mode="vim")
    )
    app.handle_key(ord("2"))
    tab = app.state.active_sql_tab
    tab.set_text("SELECT name\nFROM customers\nWHERE city = 'Roma';")
    tab.cursor_row, tab.cursor_col = 0, 0

    # Insert via A (append at end of line) + Esc back to NORMAL (stays in SQL panel!)
    _send_keys(app, "A, city")
    app.handle_key(27)
    assert app.state.active_panel == PanelId.SQL
    assert app.sql_widget.vim.mode == VimMode.NORMAL
    assert tab.lines[0] == "SELECT name, city"

    # o opens new line below and enters INSERT
    _send_keys(app, "o-- temp")
    app.handle_key(27)
    assert tab.lines[1] == "-- temp"

    # dd deletes current line, u undoes it, Ctrl+R redoes it
    _send_keys(app, "dd")
    assert "-- temp" not in tab.lines
    _send_keys(app, "u")
    assert "-- temp" in tab.lines
    app.handle_key(18)  # Ctrl+R -> Redo
    assert "-- temp" not in tab.lines

    # yyp duplicates current line
    tab.cursor_row, tab.cursor_col = 1, 0
    _send_keys(app, "yyp")
    assert tab.lines[1] == "FROM customers"
    assert tab.lines[2] == "FROM customers"
    # Dot repeat `.` pastes again
    _send_keys(app, ".")
    assert tab.lines[3] == "FROM customers"
    # 2dd deletes 2 duplicate lines
    tab.cursor_row = 2
    _send_keys(app, "2dd")
    assert tab.lines == ["SELECT name, city", "FROM customers", "WHERE city = 'Roma';"]

    # Text object ci' changes string inside single quotes
    tab.cursor_row, tab.cursor_col = 2, 15  # inside 'Roma'
    _send_keys(app, "ci'Milano")
    app.handle_key(27)
    assert tab.lines[2] == "WHERE city = 'Milano';"

    # Text object diw deletes word under cursor
    tab.cursor_row, tab.cursor_col = 0, 8  # on 'name'
    _send_keys(app, "diw")
    assert tab.lines[0] == "SELECT , city"
    _send_keys(app, "u")
    assert tab.lines[0] == "SELECT name, city"

    # r<ch>, >>, <<, gcc, J
    tab.cursor_row, tab.cursor_col = 0, 0
    _send_keys(app, "rs")
    assert tab.lines[0].startswith("sELECT")
    _send_keys(app, "~")
    assert tab.lines[0].startswith("SELECT")

    _send_keys(app, ">>")
    assert tab.lines[0].startswith("  SELECT")
    _send_keys(app, "<<")
    assert tab.lines[0].startswith("SELECT")

    _send_keys(app, "gcc")
    assert tab.lines[0].startswith("-- SELECT")
    _send_keys(app, "gcc")
    assert tab.lines[0].startswith("SELECT")

    _send_keys(app, "J")
    assert tab.lines[0] == "SELECT name, city FROM customers"

    app.close()


def test_vim_visual_mode_search_ex_commands_autocomplete_and_panel_nav(tmp_path: Path) -> None:
    db_file = _make_sample_db(tmp_path)
    app = TabulaApp(
        AppConfig(db_path=str(db_file), config_path=tmp_path / "cfg.json", editor_mode="vim")
    )
    app.handle_key(ord("2"))
    tab = app.state.active_sql_tab
    tab.set_text(
        "SELECT id, name FROM customers WHERE city = 'Milano';\n"
        "SELECT id, name FROM customers WHERE city = 'Roma';"
    )
    tab.cursor_row, tab.cursor_col = 0, 0

    # Visual-Line V + Ctrl+Enter executes ONLY the selected first line!
    _send_keys(app, "V")
    assert app.sql_widget.vim.mode == VimMode.VISUAL_LINE
    app.handle_key(KEY_CTRL_ENTER)
    assert len(app.state.grid.rows) == 1
    assert app.state.grid.rows[0][1] == "Alice"
    app.handle_key(27)
    assert app.sql_widget.vim.mode == VimMode.NORMAL

    # Visual charwise v + U uppercases selected word inclusively
    tab.cursor_row, tab.cursor_col = 0, 7  # 'id'
    _send_keys(app, "vlU")
    assert tab.lines[0].startswith("SELECT ID,")
    assert app.sql_widget.vim.mode == VimMode.NORMAL

    # Inline / search + n/N + :noh
    _send_keys(app, "/Roma")
    assert app.sql_widget.vim.mode == VimMode.SEARCH
    assert "/Roma" in "\n".join(_render_screen(app))
    app.handle_key(13)
    assert tab.cursor_row == 1
    assert app.state.search_query == "Roma"

    # Ex commands: :%s/Roma/Torino/g, :2, :run, :w, :tabnew, :tabp, :theme, :set std
    _send_keys(app, ":%s/Roma/Torino/g")
    app.handle_key(13)
    assert "'Torino'" in tab.lines[1]

    # Save via :w <file>
    out_sql = tmp_path / "saved_query.sql"
    _send_keys(app, f":w {out_sql}")
    app.handle_key(13)
    assert out_sql.exists()
    assert "Torino" in out_sql.read_text(encoding="utf-8")

    # :tabnew and :tabp
    _send_keys(app, ":tabnew")
    app.handle_key(13)
    assert len(app.state.sql_tabs) == 2
    assert app.state.active_sql_tab_index == 1

    # Ctrl+Space & Ctrl+L work seamlessly inside Vim mode!
    tab2 = app.state.active_sql_tab
    tab2.set_text("SELECT * FROM cust")
    tab2.cursor_row, tab2.cursor_col = 0, len(tab2.lines[0])
    app.handle_key(KEY_CTRL_SPACE)
    assert tab2.lines[0] == "SELECT * FROM customers"

    # Move cursor onto '*' and press Ctrl+L to expand fields!
    app.handle_key(27)
    tab2.cursor_col = 7
    app.handle_key(12)  # Ctrl+L
    assert tab2.lines[0] == "SELECT id, name, city FROM customers"

    # Execute via :run
    _send_keys(app, ":run")
    app.handle_key(13)
    assert len(app.state.grid.rows) == 3

    # :theme dracula
    _send_keys(app, ":theme dracula")
    app.handle_key(13)
    assert app.theme.name == "dracula"

    # Panel navigation from Vim NORMAL: Ctrl+W j -> Grid, Alt+1 -> Schema, Alt+3 -> Grid
    app.handle_key(23)  # Ctrl+W
    app.handle_key(ord("j"))
    assert app.state.active_panel == PanelId.GRID

    app.handle_key(ord("2"))
    app.handle_key(KEY_ALT_1)
    assert app.state.active_panel == PanelId.SCHEMA
    app.handle_key(ord("2"))
    app.handle_key(KEY_ALT_3)
    assert app.state.active_panel == PanelId.GRID

    # Switch back to standard via :set std
    app.handle_key(ord("2"))
    _send_keys(app, ":set std")
    app.handle_key(13)
    assert app.state.editor_mode == "standard"

    app.close()
