"""Context-aware curses key dispatch, extended ANSI/terminfo keys, and contextual hints."""

from __future__ import annotations

import curses
from enum import Enum, auto

from tabula.core.state import PanelId

# Synthetic key codes (> 0x1000) decoded from extended terminal escape sequences & terminfo
KEY_CTRL_ENTER = 0x1001
KEY_CTRL_SPACE = 0x1002
KEY_CTRL_LEFT = 0x1003
KEY_CTRL_RIGHT = 0x1004
KEY_CTRL_UP = 0x1005
KEY_CTRL_DOWN = 0x1006
KEY_SHIFT_UP = 0x1007
KEY_SHIFT_DOWN = 0x1008
KEY_SHIFT_LEFT = 0x1009
KEY_SHIFT_RIGHT = 0x100A
KEY_ALT_UP = 0x100B
KEY_ALT_DOWN = 0x100C
KEY_ALT_LEFT = 0x100D
KEY_ALT_RIGHT = 0x100E
KEY_CTRL_HOME = 0x100F
KEY_CTRL_END = 0x1010
KEY_SHIFT_HOME = 0x1011
KEY_SHIFT_END = 0x1012
KEY_CTRL_PGUP = 0x1013
KEY_CTRL_PGDN = 0x1014
KEY_ALT_1 = 0x1015
KEY_ALT_2 = 0x1016
KEY_ALT_3 = 0x1017
KEY_ALT_4 = 0x1018
KEY_ALT_P = 0x1019
KEY_ALT_N = 0x101A
KEY_ALT_U = 0x101B
KEY_ALT_D = 0x101C
KEY_ALT_J = 0x101D
KEY_ALT_V = 0x101E

# Map ANSI CSI/SS3/Alt escape tails (bytes after ESC) to synthetic key codes
ESCAPE_SEQUENCE_MAP: dict[str, int] = {
    # Standard arrows, Home/End, Insert/Delete, PgUp/PgDn, Shift-Tab (CSI & SS3 — needed under Kitty CSI-u)
    "[A": curses.KEY_UP,
    "[B": curses.KEY_DOWN,
    "[C": curses.KEY_RIGHT,
    "[D": curses.KEY_LEFT,
    "OA": curses.KEY_UP,
    "OB": curses.KEY_DOWN,
    "OC": curses.KEY_RIGHT,
    "OD": curses.KEY_LEFT,
    "[1;1A": curses.KEY_UP,
    "[1;1B": curses.KEY_DOWN,
    "[1;1C": curses.KEY_RIGHT,
    "[1;1D": curses.KEY_LEFT,
    "[H": curses.KEY_HOME,
    "[F": curses.KEY_END,
    "OH": curses.KEY_HOME,
    "OF": curses.KEY_END,
    "[1~": curses.KEY_HOME,
    "[4~": curses.KEY_END,
    "[7~": curses.KEY_HOME,
    "[8~": curses.KEY_END,
    "[1;1H": curses.KEY_HOME,
    "[1;1F": curses.KEY_END,
    "[2~": curses.KEY_IC,
    "[3~": curses.KEY_DC,
    "[5~": curses.KEY_PPAGE,
    "[6~": curses.KEY_NPAGE,
    "[Z": curses.KEY_BTAB,
    # Function keys F1..F12 (SS3, CSI, and Kitty CSI-u variants)
    "OP": curses.KEY_F1,
    "OQ": curses.KEY_F2,
    "OR": curses.KEY_F3,
    "OS": curses.KEY_F4,
    "[P": curses.KEY_F1,
    "[Q": curses.KEY_F2,
    "[R": curses.KEY_F3,
    "[S": curses.KEY_F4,
    "[1P": curses.KEY_F1,
    "[1Q": curses.KEY_F2,
    "[1R": curses.KEY_F3,
    "[1S": curses.KEY_F4,
    "[11~": curses.KEY_F1,
    "[12~": curses.KEY_F2,
    "[13~": curses.KEY_F3,
    "[14~": curses.KEY_F4,
    "[15~": curses.KEY_F5,
    "[17~": curses.KEY_F6,
    "[18~": curses.KEY_F7,
    "[19~": curses.KEY_F8,
    "[20~": curses.KEY_F9,
    "[20;1~": curses.KEY_F9,
    "[21~": curses.KEY_F10,
    "[23~": curses.KEY_F11,
    "[24~": curses.KEY_F12,
    # Ctrl+Enter (xterm modifyOtherKeys, kitty/CSI-u, Ghostty, WezTerm, VSCode, Windows Terminal)
    "[13;5u": KEY_CTRL_ENTER,
    "[13;5;13u": KEY_CTRL_ENTER,
    "[13;5:1u": KEY_CTRL_ENTER,
    "[27;5;13~": KEY_CTRL_ENTER,
    "[13;5~": KEY_CTRL_ENTER,
    "[10;5u": KEY_CTRL_ENTER,
    "[27;5;10~": KEY_CTRL_ENTER,
    "OM": KEY_CTRL_ENTER,
    # Plain keys under Kitty keyboard protocol (flag 1: disambiguate escape codes)
    "[27u": 27,
    "[13u": 13,
    "[9u": 9,
    "[9;2u": curses.KEY_BTAB,
    "[127u": 127,
    # Ctrl+Space & Ctrl+/ (CSI-u & modifyOtherKeys)
    "[32;5u": KEY_CTRL_SPACE,
    "[27;5;32~": KEY_CTRL_SPACE,
    "[47;5u": 31,
    "[27;5;47~": 31,
    "[95;5u": 31,
    # Ctrl+Arrows
    "[1;5A": KEY_CTRL_UP,
    "[1;5B": KEY_CTRL_DOWN,
    "[1;5C": KEY_CTRL_RIGHT,
    "[1;5D": KEY_CTRL_LEFT,
    "[5A": KEY_CTRL_UP,
    "[5B": KEY_CTRL_DOWN,
    "[5C": KEY_CTRL_RIGHT,
    "[5D": KEY_CTRL_LEFT,
    # Shift+Arrows
    "[1;2A": KEY_SHIFT_UP,
    "[1;2B": KEY_SHIFT_DOWN,
    "[1;2C": KEY_SHIFT_RIGHT,
    "[1;2D": KEY_SHIFT_LEFT,
    # Alt+Arrows (Move Line Up/Down, Switch SQL Tab Left/Right)
    "[1;3A": KEY_ALT_UP,
    "[1;3B": KEY_ALT_DOWN,
    "[1;3C": KEY_ALT_RIGHT,
    "[1;3D": KEY_ALT_LEFT,
    # Ctrl+Home / Ctrl+End / Shift+Home / Shift+End
    "[1;5H": KEY_CTRL_HOME,
    "[1;5F": KEY_CTRL_END,
    "[1;2H": KEY_SHIFT_HOME,
    "[1;2F": KEY_SHIFT_END,
    # Ctrl+PgUp / Ctrl+PgDn (switch tabs)
    "[5;5~": KEY_CTRL_PGUP,
    "[6;5~": KEY_CTRL_PGDN,
    # Alt+1..4 (instant panel switching even from inside SQL edit mode)
    "1": KEY_ALT_1,
    "2": KEY_ALT_2,
    "3": KEY_ALT_3,
    "4": KEY_ALT_4,
    # Alt+P / Alt+N (SQL query history), Alt+U (uppercase), Alt+D (delete line), Alt+J (join), Alt+V (Vim/Std)
    "p": KEY_ALT_P,
    "n": KEY_ALT_N,
    "u": KEY_ALT_U,
    "d": KEY_ALT_D,
    "j": KEY_ALT_J,
    "v": KEY_ALT_V,
}

# Map ncurses terminfo extended key names (curses.keyname) to synthetic keys
TERMINFO_KEYNAME_MAP: dict[bytes, int] = {
    b"kLFT5": KEY_CTRL_LEFT,
    b"kRIT5": KEY_CTRL_RIGHT,
    b"kUP5": KEY_CTRL_UP,
    b"kDN5": KEY_CTRL_DOWN,
    b"kUP": KEY_SHIFT_UP,
    b"kDN": KEY_SHIFT_DOWN,
    b"kLFT": KEY_SHIFT_LEFT,
    b"kRIT": KEY_SHIFT_RIGHT,
    b"kUP3": KEY_ALT_UP,
    b"kDN3": KEY_ALT_DOWN,
    b"kLFT3": KEY_ALT_LEFT,
    b"kRIT3": KEY_ALT_RIGHT,
    b"kHOM5": KEY_CTRL_HOME,
    b"kEND5": KEY_CTRL_END,
    b"kPRV5": KEY_CTRL_PGUP,
    b"kNXT5": KEY_CTRL_PGDN,
}


def decode_escape_sequence(tail: str) -> int | None:
    """Decode ANSI CSI/SS3, xterm modifyOtherKeys, and Kitty CSI-u sequences after ESC."""
    direct = ESCAPE_SEQUENCE_MAP.get(tail)
    if direct is not None:
        return direct

    code: int | None = None
    mod: int = 1

    # Kitty CSI-u: `[<code>u` or `[<code>;<mod>u` (strip optional `:event` / `;shifted`)
    if tail.startswith("[") and tail.endswith("u"):
        parts = tail[1:-1].split(";")
        try:
            code = int(parts[0].split(":")[0])
            mod = int(parts[1].split(":")[0]) if len(parts) >= 2 and parts[1] else 1
        except ValueError:
            return None
    # xterm modifyOtherKeys: `[27;<mod>;<code>~`
    elif tail.startswith("[27;") and tail.endswith("~"):
        parts = tail[1:-1].split(";")
        if len(parts) == 3:
            try:
                mod = int(parts[1])
                code = int(parts[2])
            except ValueError:
                return None

    if code is None:
        return None

    mod_bits = max(0, mod - 1)
    has_shift = bool(mod_bits & 1)
    has_alt = bool(mod_bits & 2)
    has_ctrl = bool(mod_bits & 4)

    if code == 27 and not (has_ctrl or has_alt):
        return 27
    if code in (13, 10):
        return KEY_CTRL_ENTER if has_ctrl else 13
    if code == 32 and has_ctrl:
        return KEY_CTRL_SPACE
    if code == 9:
        return curses.KEY_BTAB if has_shift else 9
    if code == 127 and not (has_ctrl or has_alt):
        return 127
    if code in (47, 95) and has_ctrl:
        return 31  # Ctrl+/
    if has_ctrl and not has_alt:
        if 97 <= code <= 122:
            return code - 96  # Ctrl+a..z -> 1..26
        if 65 <= code <= 90:
            return code - 64  # Ctrl+A..Z -> 1..26
    if has_alt and not has_ctrl:
        alt_map = {
            ord("1"): KEY_ALT_1,
            ord("2"): KEY_ALT_2,
            ord("3"): KEY_ALT_3,
            ord("4"): KEY_ALT_4,
            ord("d"): KEY_ALT_D,
            ord("j"): KEY_ALT_J,
            ord("n"): KEY_ALT_N,
            ord("p"): KEY_ALT_P,
            ord("u"): KEY_ALT_U,
            ord("v"): KEY_ALT_V,
        }
        return alt_map.get(code)
    return None


def normalize_curses_key(key: int) -> int:
    """Translate high ncurses terminfo keycodes (e.g. ``kRIT5``) to synthetic Tabula keys."""
    if key > 255:
        try:
            name = curses.keyname(key)
        except (curses.error, ValueError):
            return key
        if name in TERMINFO_KEYNAME_MAP:
            return TERMINFO_KEYNAME_MAP[name]
    return key


class Action(Enum):
    """High-level user actions mapped from raw curses key codes."""

    NOOP = auto()
    QUIT = auto()
    HELP = auto()
    OPEN_THEME_PICKER = auto()
    TOGGLE_EDITOR_MODE = auto()
    FOCUS_SCHEMA = auto()
    FOCUS_SQL = auto()
    FOCUS_GRID = auto()
    FOCUS_INSPECTOR = auto()
    NEXT_PANEL = auto()
    PREV_PANEL = auto()
    TOGGLE_ZOOM = auto()
    REFRESH = auto()
    INTEGRITY_CHECK = auto()
    TOGGLE_INTERNAL_TABLES = auto()

    # Navigation
    UP = auto()
    DOWN = auto()
    LEFT = auto()
    RIGHT = auto()
    PAGE_UP = auto()
    PAGE_DOWN = auto()
    HOME = auto()
    END = auto()
    FIRST_COL = auto()
    LAST_COL = auto()
    ACTIVATE = auto()
    TOGGLE_EXPAND = auto()

    # Grid & Staging
    EDIT_CELL = auto()
    VIEW_RECORD = auto()
    INSERT_ROW = auto()
    DELETE_ROW = auto()
    SORT_COLUMN = auto()
    FILTER_WHERE = auto()
    CLEAR_FILTER = auto()
    UNDO = auto()
    REDO = auto()
    COMMIT_PREVIEW = auto()
    ROLLBACK_STAGING = auto()
    EXPORT = auto()

    # SQL Editor (Notepad++-style)
    ENTER_EDIT_MODE = auto()
    EXIT_EDIT_MODE = auto()
    EXECUTE_SQL = auto()
    SQL_AUTOCOMPLETE_SMART = auto()   # Ctrl+Space: context-aware tables, views & fields
    SQL_AUTOCOMPLETE_FIELDS = auto()  # Ctrl+L: resolve fields of current table (and expand *)
    SQL_FIND = auto()
    SQL_FIND_NEXT = auto()
    SQL_REPLACE = auto()
    SQL_GOTO_LINE = auto()
    SQL_SAVE_FILE = auto()
    SQL_OPEN_FILE = auto()
    NEW_TAB = auto()
    CLOSE_TAB = auto()
    NEXT_TAB = auto()
    PREV_TAB = auto()
    HISTORY_PREV = auto()
    HISTORY_NEXT = auto()


class KeyMap:
    """Translates curses key integers into semantic ``Action`` values."""

    def resolve(self, key: int, panel: PanelId, *, sql_insert_mode: bool = False) -> Action:
        """Map a curses key code in the context of the active panel."""
        if key == -1:
            return Action.NOOP

        # Global function/Alt keys that work everywhere (including inside SQL edit mode)
        alt_panel_map: dict[int, Action] = {
            KEY_ALT_1: Action.FOCUS_SCHEMA,
            KEY_ALT_2: Action.FOCUS_SQL,
            KEY_ALT_3: Action.FOCUS_GRID,
            KEY_ALT_4: Action.FOCUS_INSPECTOR,
            curses.KEY_F6: Action.NEXT_PANEL,
            curses.KEY_F9: Action.TOGGLE_EDITOR_MODE,
            KEY_ALT_V: Action.TOGGLE_EDITOR_MODE,
        }
        if key in alt_panel_map:
            return alt_panel_map[key]

        # SQL editor edit mode: Notepad++-style direct editing + command shortcuts
        if panel == PanelId.SQL and sql_insert_mode:
            if key == 27:  # ESC -> switch to panel navigation mode
                return Action.EXIT_EDIT_MODE
            if key in (KEY_CTRL_ENTER, 10, curses.KEY_F5, 18):  # Ctrl+Enter / Ctrl+J / F5 / Ctrl+R
                return Action.EXECUTE_SQL
            if key in (0, KEY_CTRL_SPACE):  # Ctrl+Space -> smart table/view/field completion
                return Action.SQL_AUTOCOMPLETE_SMART
            if key == 12:  # Ctrl+L -> resolve fields of current table (or expand *)
                return Action.SQL_AUTOCOMPLETE_FIELDS
            if key == curses.KEY_F1:
                return Action.HELP
            if key == 6:  # Ctrl+F -> Find
                return Action.SQL_FIND
            if key == curses.KEY_F3:  # F3 -> Find Next
                return Action.SQL_FIND_NEXT
            if key in (8, curses.KEY_F4):  # Ctrl+H / F4 -> Find & Replace
                return Action.SQL_REPLACE
            if key == 7:  # Ctrl+G -> Go to Line
                return Action.SQL_GOTO_LINE
            if key == 19:  # Ctrl+S -> Save SQL file
                return Action.SQL_SAVE_FILE
            if key == 15:  # Ctrl+O -> Open SQL file
                return Action.SQL_OPEN_FILE
            if key == 14:  # Ctrl+N -> New tab
                return Action.NEW_TAB
            if key == 23:  # Ctrl+W -> Close tab
                return Action.CLOSE_TAB
            if key in (KEY_CTRL_PGUP, KEY_ALT_LEFT):
                return Action.PREV_TAB
            if key in (KEY_CTRL_PGDN, KEY_ALT_RIGHT):
                return Action.NEXT_TAB
            if key == KEY_ALT_P:
                return Action.HISTORY_PREV
            if key == KEY_ALT_N:
                return Action.HISTORY_NEXT
            if key == 17:  # Ctrl+Q -> Quit
                return Action.QUIT
            return Action.NOOP

        # Global shortcuts (normal mode)
        global_map: dict[int, Action] = {
            ord("q"): Action.QUIT,
            17: Action.QUIT,  # Ctrl+Q
            ord("?"): Action.HELP,
            curses.KEY_F1: Action.HELP,
            ord("T"): Action.OPEN_THEME_PICKER,
            ord("V"): Action.TOGGLE_EDITOR_MODE,
            ord("1"): Action.FOCUS_SCHEMA,
            ord("2"): Action.FOCUS_SQL,
            ord("3"): Action.FOCUS_GRID,
            ord("4"): Action.FOCUS_INSPECTOR,
            9: Action.NEXT_PANEL,  # Tab
            curses.KEY_BTAB: Action.PREV_PANEL,
            ord("z"): Action.TOGGLE_ZOOM,
            ord("r"): Action.REFRESH,
            ord("I"): Action.INTEGRITY_CHECK,
            ord("c"): Action.COMMIT_PREVIEW,
            ord("R"): Action.ROLLBACK_STAGING,
            ord("u"): Action.UNDO,
            ord("U"): Action.REDO,
            18: Action.EXECUTE_SQL if panel == PanelId.SQL else Action.REDO,  # Ctrl+R
            KEY_CTRL_ENTER: Action.EXECUTE_SQL,
            curses.KEY_F5: Action.EXECUTE_SQL,
            ord("x"): Action.EXPORT,
        }
        if key in global_map:
            return global_map[key]

        # Common movement keys
        move_map: dict[int, Action] = {
            curses.KEY_UP: Action.UP,
            ord("k"): Action.UP,
            curses.KEY_DOWN: Action.DOWN,
            ord("j"): Action.DOWN,
            curses.KEY_LEFT: Action.LEFT,
            ord("h"): Action.LEFT,
            curses.KEY_RIGHT: Action.RIGHT,
            ord("l"): Action.RIGHT,
            curses.KEY_PPAGE: Action.PAGE_UP,
            curses.KEY_NPAGE: Action.PAGE_DOWN,
            curses.KEY_HOME: Action.HOME,
            ord("g"): Action.HOME,
            curses.KEY_END: Action.END,
            ord("G"): Action.END,
            10: Action.ACTIVATE,
            13: Action.ACTIVATE,
            curses.KEY_ENTER: Action.ACTIVATE,
        }
        if key in move_map:
            return move_map[key]

        # Panel-specific shortcuts
        if panel == PanelId.SCHEMA:
            if key == ord(" "):
                return Action.TOGGLE_EXPAND
            if key == ord("i"):
                return Action.TOGGLE_INTERNAL_TABLES

        elif panel == PanelId.GRID:
            grid_map: dict[int, Action] = {
                ord("e"): Action.EDIT_CELL,
                curses.KEY_F2: Action.EDIT_CELL,
                ord("v"): Action.VIEW_RECORD,
                ord(" "): Action.VIEW_RECORD,
                ord("a"): Action.INSERT_ROW,
                ord("d"): Action.DELETE_ROW,
                ord("s"): Action.SORT_COLUMN,
                ord("/"): Action.FILTER_WHERE,
                ord("\\"): Action.CLEAR_FILTER,
                ord("n"): Action.PAGE_DOWN,
                ord("p"): Action.PAGE_UP,
                ord("0"): Action.FIRST_COL,
                ord("$"): Action.LAST_COL,
            }
            if key in grid_map:
                return grid_map[key]

        elif panel == PanelId.SQL:
            sql_map: dict[int, Action] = {
                10: Action.EXECUTE_SQL,  # Ctrl+J / Ctrl+Enter on legacy terminals
                ord("i"): Action.ENTER_EDIT_MODE,
                ord("e"): Action.ENTER_EDIT_MODE,
                0: Action.SQL_AUTOCOMPLETE_SMART,
                KEY_CTRL_SPACE: Action.SQL_AUTOCOMPLETE_SMART,
                12: Action.SQL_AUTOCOMPLETE_FIELDS,
                6: Action.SQL_FIND,
                curses.KEY_F3: Action.SQL_FIND_NEXT,
                8: Action.SQL_REPLACE,
                curses.KEY_F4: Action.SQL_REPLACE,
                7: Action.SQL_GOTO_LINE,
                19: Action.SQL_SAVE_FILE,
                15: Action.SQL_OPEN_FILE,
                ord("t"): Action.NEW_TAB,
                ord("w"): Action.CLOSE_TAB,
                ord("["): Action.PREV_TAB,
                ord("]"): Action.NEXT_TAB,
                ord("p"): Action.HISTORY_PREV,
                ord("n"): Action.HISTORY_NEXT,
            }
            if key in sql_map:
                return sql_map[key]

        elif panel == PanelId.INSPECTOR:
            if key == ord("["):
                return Action.LEFT
            if key == ord("]"):
                return Action.RIGHT

        return Action.NOOP

    @staticmethod
    def hints_for(
        panel: PanelId,
        *,
        sql_insert_mode: bool = False,
        editor_mode: str = "standard",
        vim_mode: str = "NORMAL",
    ) -> list[tuple[str, str]]:
        """Return contextual (key, label) pairs for the bottom status bar."""
        if panel == PanelId.SQL and editor_mode == "vim" and vim_mode != "NAV":
            if vim_mode == "INSERT":
                return [
                    ("Esc", "Vim Cmd"),
                    ("^↵/F5", "Run"),
                    ("^Space", "Compl"),
                    ("^L", "Fields"),
                    ("F6", "Panel"),
                    ("F9", "NORMAL"),
                ]
            if vim_mode in ("VISUAL", "V-LINE"):
                return [
                    ("d/x/c/y", "Op"),
                    (">/<", "Indent"),
                    ("gc", "Comment"),
                    ("u/U/~", "Case"),
                    ("^↵/F5", "Run Sel"),
                    ("F9", "NORMAL"),
                ]
            if vim_mode in ("CMD", "SEARCH"):
                return [
                    ("Enter", "Exec"),
                    ("Esc", "Cancel"),
                    (":run", "Run SQL"),
                    (":w/:e", "Save/Open"),
                    (":%s/a/b/g", "Replace"),
                    ("F9", "NORMAL"),
                ]
            return [
                ("i/a/o", "Insert"),
                ("Esc", "Nav/Panels"),
                ("Tab/F6", "Panels"),
                ("F9", "NORMAL"),
                ("^↵/F5", "Run"),
                ("^Space/^L", "Compl/Col"),
                ("dd/yyp", "Del/Dup"),
                (":", "Cmd"),
            ]

        if panel == PanelId.SQL and sql_insert_mode:
            return [
                ("Esc", "Nav/Panels"),
                ("F6", "Panel"),
                ("F9", "VIM"),
                ("^↵/F5", "Run"),
                ("^Space", "Compl"),
                ("^L", "Fields"),
                ("^D/^K", "Dup/Del"),
                ("Alt+J", "Join"),
            ]

        common = [
            ("1-4/Tab/F6", "Panels"),
            ("z", "Zoom"),
            ("T", "Theme"),
            ("F9", "NORMAL↔VIM"),
            ("c", "Commit"),
            ("?", "Help"),
            ("q", "Quit"),
        ]
        if panel == PanelId.SCHEMA:
            return [
                ("j/k", "Move"),
                ("Enter", "Open"),
                ("Space", "Fold"),
                ("i", "Internal"),
                ("r", "Refresh"),
                *common,
            ]
        if panel == PanelId.SQL:
            return [
                ("e/i/Enter", "Edit"),
                ("^Enter/F5", "Run"),
                ("^Space", "Complete"),
                ("^L", "Fields"),
                ("^F/^H", "Find"),
                ("t/w", "Tab+/-"),
                ("[/]", "Switch"),
                ("p/n", "History"),
                *common,
            ]
        if panel == PanelId.INSPECTOR:
            return [
                ("h/l", "Subtab"),
                ("j/k", "Scroll"),
                ("I", "Integrity"),
                *common,
            ]
        # Data Grid
        return [
            ("h/j/k/l", "Nav"),
            ("v/Space", "Record"),
            ("e/Enter", "Edit"),
            ("a/d", "Add/Del"),
            ("s", "Sort"),
            ("/", "Filter"),
            ("u/U", "Undo/Redo"),
            ("x", "Export"),
            *common,
        ]
