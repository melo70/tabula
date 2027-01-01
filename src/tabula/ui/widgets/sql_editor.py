"""Multi-tab SQL editor widget with basic keyword highlighting and query history."""

from __future__ import annotations

import curses
import re

from tabula.core.state import PanelId, SqlTabState, StateStore
from tabula.ui.renderer import Rect, SafeRenderer
from tabula.ui.theme import ColorRole
from tabula.ui.widgets.base import Panel

_SQL_KEYWORDS = frozenset(
    {
        "SELECT",
        "FROM",
        "WHERE",
        "INSERT",
        "INTO",
        "VALUES",
        "UPDATE",
        "SET",
        "DELETE",
        "CREATE",
        "TABLE",
        "VIEW",
        "INDEX",
        "TRIGGER",
        "DROP",
        "ALTER",
        "JOIN",
        "LEFT",
        "RIGHT",
        "INNER",
        "OUTER",
        "ON",
        "GROUP",
        "ORDER",
        "BY",
        "LIMIT",
        "OFFSET",
        "AS",
        "AND",
        "OR",
        "NOT",
        "NULL",
        "IS",
        "IN",
        "PRAGMA",
        "BEGIN",
        "COMMIT",
        "ROLLBACK",
        "PRIMARY",
        "KEY",
        "FOREIGN",
        "REFERENCES",
        "DISTINCT",
        "COUNT",
        "HAVING",
        "UNION",
        "WITH",
        "EXPLAIN",
    }
)

_TOKEN_RE = re.compile(r"('(?:''|[^'])*'|\b[A-Za-z_][A-Za-z0-9_]*\b|--.*$)")


class SqlEditorWidget(Panel):
    """Multi-tab SQL editor residing in the top-right dashboard pane."""

    def __init__(self, state: StateStore) -> None:
        super().__init__(PanelId.SQL, state)

    @property
    def title(self) -> str:
        return "[2] SQL | [4] Inspector"

    def right_badge(self) -> str:
        mode = "INSERT" if self._state.sql_insert_mode else "NORMAL"
        return f"{mode} ({self._state.active_sql_tab_index + 1}/{len(self._state.sql_tabs)})"

    def handle_insert_key(self, key: int) -> bool:
        """Process a raw keystroke while the SQL editor is in INSERT mode."""
        tab = self._state.active_sql_tab
        self._clamp_cursor(tab)

        if key in (curses.KEY_LEFT,):
            if tab.cursor_col > 0:
                tab.cursor_col -= 1
            elif tab.cursor_row > 0:
                tab.cursor_row -= 1
                tab.cursor_col = len(tab.lines[tab.cursor_row])
            return True

        if key in (curses.KEY_RIGHT,):
            line_len = len(tab.lines[tab.cursor_row])
            if tab.cursor_col < line_len:
                tab.cursor_col += 1
            elif tab.cursor_row + 1 < len(tab.lines):
                tab.cursor_row += 1
                tab.cursor_col = 0
            return True

        if key in (curses.KEY_UP,):
            if tab.cursor_row > 0:
                tab.cursor_row -= 1
                tab.cursor_col = min(tab.cursor_col, len(tab.lines[tab.cursor_row]))
            return True

        if key in (curses.KEY_DOWN,):
            if tab.cursor_row + 1 < len(tab.lines):
                tab.cursor_row += 1
                tab.cursor_col = min(tab.cursor_col, len(tab.lines[tab.cursor_row]))
            return True

        if key == curses.KEY_HOME:
            tab.cursor_col = 0
            return True

        if key == curses.KEY_END:
            tab.cursor_col = len(tab.lines[tab.cursor_row])
            return True

        if key in (10, 13, curses.KEY_ENTER):
            line = tab.lines[tab.cursor_row]
            before = line[: tab.cursor_col]
            after = line[tab.cursor_col :]
            tab.lines[tab.cursor_row] = before
            tab.lines.insert(tab.cursor_row + 1, after)
            tab.cursor_row += 1
            tab.cursor_col = 0
            return True

        if key in (curses.KEY_BACKSPACE, 127, 8):
            if tab.cursor_col > 0:
                line = tab.lines[tab.cursor_row]
                tab.lines[tab.cursor_row] = line[: tab.cursor_col - 1] + line[tab.cursor_col :]
                tab.cursor_col -= 1
            elif tab.cursor_row > 0:
                prev_len = len(tab.lines[tab.cursor_row - 1])
                tab.lines[tab.cursor_row - 1] += tab.lines.pop(tab.cursor_row)
                tab.cursor_row -= 1
                tab.cursor_col = prev_len
            return True

        if key == curses.KEY_DC:
            line = tab.lines[tab.cursor_row]
            if tab.cursor_col < len(line):
                tab.lines[tab.cursor_row] = line[: tab.cursor_col] + line[tab.cursor_col + 1 :]
            elif tab.cursor_row + 1 < len(tab.lines):
                tab.lines[tab.cursor_row] += tab.lines.pop(tab.cursor_row + 1)
            return True

        if key == 9:  # Tab -> 2 spaces
            line = tab.lines[tab.cursor_row]
            tab.lines[tab.cursor_row] = line[: tab.cursor_col] + "  " + line[tab.cursor_col :]
            tab.cursor_col += 2
            return True

        if 32 <= key <= 126:
            ch = chr(key)
            line = tab.lines[tab.cursor_row]
            tab.lines[tab.cursor_row] = line[: tab.cursor_col] + ch + line[tab.cursor_col :]
            tab.cursor_col += 1
            return True

        return False

    def load_history(self, delta: int) -> None:
        """Navigate session SQL history into the active buffer."""
        history = self._state.query_history
        if not history:
            return
        idx = self._state.query_history_index
        if idx < 0:
            idx = len(history)
        idx = max(0, min(len(history) - 1, idx + delta))
        self._state.query_history_index = idx
        self._state.active_sql_tab.set_text(history[idx])

    @staticmethod
    def _clamp_cursor(tab: SqlTabState) -> None:
        if not tab.lines:
            tab.lines = [""]
        tab.cursor_row = max(0, min(tab.cursor_row, len(tab.lines) - 1))
        tab.cursor_col = max(0, min(tab.cursor_col, len(tab.lines[tab.cursor_row])))

    def _render_content(
        self,
        renderer: SafeRenderer,
        inner: Rect,
        *,
        focused: bool,
    ) -> None:
        if inner.height < 2:
            return

        # Row 0: SQL tab bar
        cur_x = inner.x
        for i, sql_tab in enumerate(self._state.sql_tabs):
            active = i == self._state.active_sql_tab_index
            label = f" {sql_tab.title} "
            if cur_x + len(label) > inner.right:
                break
            renderer.put_str(
                inner.y,
                cur_x,
                label,
                role=ColorRole.SELECTED if active else ColorRole.MUTED,
                max_width=inner.right - cur_x,
            )
            cur_x += len(label) + 1

        tab = self._state.active_sql_tab
        self._clamp_cursor(tab)

        # Reserve bottom line for execution feedback when height >= 3
        has_footer = inner.height >= 3
        editor_h = inner.height - 2 if has_footer else inner.height - 1
        editor_y = inner.y + 1
        gutter_w = 4  # " 12 "
        text_x = inner.x + gutter_w
        text_w = max(1, inner.width - gutter_w)

        if tab.cursor_row < tab.scroll_row:
            tab.scroll_row = tab.cursor_row
        elif tab.cursor_row >= tab.scroll_row + max(1, editor_h):
            tab.scroll_row = tab.cursor_row - max(1, editor_h) + 1

        if tab.cursor_col < tab.scroll_col:
            tab.scroll_col = tab.cursor_col
        elif tab.cursor_col >= tab.scroll_col + text_w:
            tab.scroll_col = tab.cursor_col - text_w + 1

        for offset in range(max(0, editor_h)):
            line_idx = tab.scroll_row + offset
            y = editor_y + offset
            if line_idx >= len(tab.lines):
                renderer.put_str(y, inner.x, "  ~ ", role=ColorRole.MUTED, max_width=gutter_w)
                continue

            renderer.put_str(
                y,
                inner.x,
                f"{line_idx + 1:>3} ",
                role=ColorRole.MUTED,
                max_width=gutter_w,
            )
            raw_line = tab.lines[line_idx]
            visible = raw_line[tab.scroll_col : tab.scroll_col + text_w]
            self._render_highlighted_line(renderer, y, text_x, visible, text_w)

            # Visual block cursor in INSERT mode (or subtle cursor in focused NORMAL mode)
            if focused and line_idx == tab.cursor_row:
                cx = tab.cursor_col - tab.scroll_col
                if 0 <= cx < text_w:
                    ch = raw_line[tab.cursor_col] if tab.cursor_col < len(raw_line) else " "
                    renderer.put_str(
                        y,
                        text_x + cx,
                        ch,
                        role=ColorRole.SELECTED if self._state.sql_insert_mode else ColorRole.DEFAULT,
                        max_width=1,
                        reverse=not self._state.sql_insert_mode,
                    )

        if has_footer:
            footer_y = inner.bottom - 1
            if tab.last_message:
                msg = tab.last_message
            else:
                msg = "Press 'e'/'i' to edit SQL, F5 or Ctrl+R to run."
            renderer.put_str(
                footer_y,
                inner.x,
                renderer.clip(msg, inner.width),
                role=ColorRole.MUTED,
                max_width=inner.width,
            )

    @staticmethod
    def _render_highlighted_line(
        renderer: SafeRenderer,
        y: int,
        x: int,
        line: str,
        max_width: int,
    ) -> None:
        """Render a single SQL line with lightweight keyword/string/comment highlighting."""
        if not line:
            return
        pos = 0
        for match in _TOKEN_RE.finditer(line):
            start, end = match.span()
            if start > pos:
                renderer.put_str(
                    y,
                    x + pos,
                    line[pos:start],
                    role=ColorRole.DEFAULT,
                    max_width=max(0, max_width - pos),
                )
            token = match.group(0)
            if token.startswith("--"):
                role = ColorRole.MUTED
            elif token.startswith("'"):
                role = ColorRole.SQL_STRING
            elif token.upper() in _SQL_KEYWORDS:
                role = ColorRole.SQL_KEYWORD
            else:
                role = ColorRole.DEFAULT
            renderer.put_str(
                y,
                x + start,
                token,
                role=role,
                max_width=max(0, max_width - start),
            )
            pos = end
        if pos < len(line):
            renderer.put_str(
                y,
                x + pos,
                line[pos:],
                role=ColorRole.DEFAULT,
                max_width=max(0, max_width - pos),
            )
