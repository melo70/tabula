"""Context-aware curses key dispatch and contextual keybinding hints."""

from __future__ import annotations

import curses
from enum import Enum, auto

from tabula.core.state import PanelId


class Action(Enum):
    """High-level user actions mapped from raw curses key codes."""

    NOOP = auto()
    QUIT = auto()
    HELP = auto()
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
    ACTIVATE = auto()
    TOGGLE_EXPAND = auto()

    # Grid & Staging
    EDIT_CELL = auto()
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

    # SQL Editor
    ENTER_EDIT_MODE = auto()
    EXIT_EDIT_MODE = auto()
    EXECUTE_SQL = auto()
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

        # SQL editor insert mode intercepts printable/editing keys separately
        if panel == PanelId.SQL and sql_insert_mode:
            if key == 27:  # ESC
                return Action.EXIT_EDIT_MODE
            if key in (curses.KEY_F5, 18):  # F5 or Ctrl+R
                return Action.EXECUTE_SQL
            if key == 14:  # Ctrl+N
                return Action.NEW_TAB
            if key == 23:  # Ctrl+W
                return Action.CLOSE_TAB
            return Action.NOOP

        # Global shortcuts (normal mode)
        global_map: dict[int, Action] = {
            ord("q"): Action.QUIT,
            ord("?"): Action.HELP,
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
                ord("a"): Action.INSERT_ROW,
                ord("d"): Action.DELETE_ROW,
                ord("s"): Action.SORT_COLUMN,
                ord("/"): Action.FILTER_WHERE,
                ord("\\"): Action.CLEAR_FILTER,
                ord("n"): Action.PAGE_DOWN,
                ord("p"): Action.PAGE_UP,
            }
            if key in grid_map:
                return grid_map[key]

        elif panel == PanelId.SQL:
            sql_map: dict[int, Action] = {
                ord("i"): Action.ENTER_EDIT_MODE,
                ord("e"): Action.ENTER_EDIT_MODE,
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
    def hints_for(panel: PanelId, *, sql_insert_mode: bool = False) -> list[tuple[str, str]]:
        """Return contextual (key, label) pairs for the bottom status bar."""
        if panel == PanelId.SQL and sql_insert_mode:
            return [
                ("Esc", "Normal"),
                ("F5/^R", "Run SQL"),
                ("^N", "New Tab"),
                ("^W", "Close Tab"),
            ]

        common = [
            ("1-4/Tab", "Panels"),
            ("z", "Zoom"),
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
                ("e/i", "Edit"),
                ("F5/^R", "Run"),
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
            ("e/Enter", "Edit"),
            ("a", "Add"),
            ("d", "Del"),
            ("s", "Sort"),
            ("/", "Filter"),
            ("u/U", "Undo/Redo"),
            ("n/p", "Page"),
            ("x", "Export"),
            *common,
        ]
