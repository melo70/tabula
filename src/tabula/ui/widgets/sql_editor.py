"""Notepad++-inspired multi-tab SQL editor with Ctrl+Space smart autocomplete and Ctrl+L field resolver."""

from __future__ import annotations

import curses
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from tabula.core.state import PanelId, SqlTabState, StateStore
from tabula.db.introspection import TableDetails
from tabula.ui.keymap import (
    KEY_ALT_D,
    KEY_ALT_DOWN,
    KEY_ALT_J,
    KEY_ALT_U,
    KEY_ALT_UP,
    KEY_CTRL_END,
    KEY_CTRL_HOME,
    KEY_CTRL_LEFT,
    KEY_CTRL_RIGHT,
    KEY_SHIFT_DOWN,
    KEY_SHIFT_END,
    KEY_SHIFT_HOME,
    KEY_SHIFT_LEFT,
    KEY_SHIFT_RIGHT,
    KEY_SHIFT_UP,
)
from tabula.ui.renderer import BorderPill, Rect, SafeRenderer
from tabula.ui.theme import ColorRole
from tabula.ui.widgets.base import Panel
from tabula.ui.widgets.vim_engine import VimEngine, VimMode, VimOutcome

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
        "CROSS",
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
        "LIKE",
        "BETWEEN",
        "CASE",
        "WHEN",
        "THEN",
        "ELSE",
        "END",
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
        "SUM",
        "AVG",
        "MIN",
        "MAX",
        "ROUND",
        "COALESCE",
        "HAVING",
        "UNION",
        "ALL",
        "WITH",
        "EXPLAIN",
        "ASC",
        "DESC",
    }
)

_TOKEN_RE = re.compile(
    r"('(?:''|[^'])*'|--.*$|\b[0-9]+(?:\.[0-9]+)?\b|\b[A-Za-z_][A-Za-z0-9_]*\b)"
)
_TABLE_REF_RE = re.compile(
    r"\b(?:FROM|JOIN|UPDATE|INTO)\s+(?:\"([^\"]+)\"|`([^`]+)`|([A-Za-z_][A-Za-z0-9_]*))"
    r"(?:\s+(?:AS\s+)?([A-Za-z_][A-Za-z0-9_]*))?",
    re.IGNORECASE,
)
_TABLE_CONTEXT_RE = re.compile(
    r"(?:\b(?:FROM|JOIN|UPDATE|INTO|TABLE)\s+|\bPRAGMA\s+table_info\s*\(\s*)$",
    re.IGNORECASE,
)
_STMT_START_RE = re.compile(r"(?:^|;)(?:\s|--[^\n]*\n)*$")
_ORDER_GROUP_RE = re.compile(r"\b(?:ORDER|GROUP)\s+$", re.IGNORECASE)
_JOIN_MODIFIER_RE = re.compile(r"\b(?:LEFT|RIGHT|INNER|OUTER|CROSS)\s+$", re.IGNORECASE)
_AFTER_FROM_TABLE_RE = re.compile(
    r"\b(?:FROM|JOIN)\s+(?:\"[^\"]+\"|`[^`]+`|[A-Za-z_][A-Za-z0-9_]*)(?:\s+(?:AS\s+)?[A-Za-z_][A-Za-z0-9_]*)?\s+$",
    re.IGNORECASE,
)

_SQL_STMT_KEYWORDS: tuple[tuple[str, str], ...] = (
    ("SELECT", "SQL"),
    ("INSERT INTO", "SQL"),
    ("UPDATE", "SQL"),
    ("DELETE FROM", "SQL"),
    ("WITH", "SQL"),
    ("CREATE TABLE", "SQL"),
    ("CREATE VIEW", "SQL"),
    ("CREATE INDEX", "SQL"),
    ("CREATE TRIGGER", "SQL"),
    ("ALTER TABLE", "SQL"),
    ("DROP TABLE", "SQL"),
    ("DROP VIEW", "SQL"),
    ("DROP INDEX", "SQL"),
    ("PRAGMA", "SQL"),
    ("EXPLAIN QUERY PLAN", "SQL"),
    ("BEGIN", "SQL"),
    ("COMMIT", "SQL"),
    ("ROLLBACK", "SQL"),
    ("VACUUM", "SQL"),
)

_SQL_CLAUSE_KEYWORDS: tuple[tuple[str, str], ...] = (
    ("WHERE", "CLAUSE"),
    ("ORDER BY", "CLAUSE"),
    ("GROUP BY", "CLAUSE"),
    ("HAVING", "CLAUSE"),
    ("LIMIT", "CLAUSE"),
    ("OFFSET", "CLAUSE"),
    ("FROM", "CLAUSE"),
    ("JOIN", "CLAUSE"),
    ("LEFT JOIN", "CLAUSE"),
    ("INNER JOIN", "CLAUSE"),
    ("CROSS JOIN", "CLAUSE"),
    ("ON", "CLAUSE"),
    ("USING", "CLAUSE"),
    ("SELECT", "SQL"),
    ("DISTINCT", "SQL"),
    ("AND", "SQL"),
    ("OR", "SQL"),
    ("NOT", "SQL"),
    ("IN", "SQL"),
    ("LIKE", "SQL"),
    ("BETWEEN", "SQL"),
    ("IS NULL", "SQL"),
    ("IS NOT NULL", "SQL"),
    ("EXISTS", "SQL"),
    ("AS", "SQL"),
    ("ASC", "SQL"),
    ("DESC", "SQL"),
    ("SET", "CLAUSE"),
    ("VALUES", "CLAUSE"),
    ("INTO", "CLAUSE"),
    ("UNION", "CLAUSE"),
    ("UNION ALL", "CLAUSE"),
    ("CASE", "SQL"),
    ("WHEN", "SQL"),
    ("THEN", "SQL"),
    ("ELSE", "SQL"),
    ("END", "SQL"),
    ("NULL", "SQL"),
    ("COUNT(", "FUNC"),
    ("SUM(", "FUNC"),
    ("AVG(", "FUNC"),
    ("MIN(", "FUNC"),
    ("MAX(", "FUNC"),
    ("ROUND(", "FUNC"),
    ("COALESCE(", "FUNC"),
    ("IFNULL(", "FUNC"),
    ("LOWER(", "FUNC"),
    ("UPPER(", "FUNC"),
    ("LENGTH(", "FUNC"),
    ("SUBSTR(", "FUNC"),
    ("DATE(", "FUNC"),
    ("DATETIME(", "FUNC"),
    ("STRFTIME(", "FUNC"),
)


@dataclass
class AutocompletePopup:
    """Floating inline completion popup triggered by Ctrl+Space (tables/fields) or Ctrl+L (fields)."""

    active: bool = False
    header_title: str = "Complete"
    table_name: str = ""
    start_col: int = 0
    prefix: str = ""
    all_items: list[tuple[str, str]] = field(default_factory=list)  # (insert_text, meta_label)
    filtered: list[tuple[str, str]] = field(default_factory=list)
    selected_idx: int = 0
    column_names: list[str] = field(default_factory=list)

    def close(self) -> None:
        self.active = False
        self.all_items.clear()
        self.filtered.clear()
        self.column_names.clear()
        self.selected_idx = 0

    def apply_filter(self, prefix: str) -> None:
        self.prefix = prefix
        needle = prefix.lower()
        if not needle:
            self.filtered = list(self.all_items)
        else:
            starts = [item for item in self.all_items if item[0].lower().startswith(needle)]
            contains = [
                item
                for item in self.all_items
                if needle in item[0].lower() and item not in starts
            ]
            self.filtered = starts + contains
        if not self.filtered:
            self.selected_idx = 0
        else:
            self.selected_idx = max(0, min(self.selected_idx, len(self.filtered) - 1))


TableDetailsLookup = Callable[[str], TableDetails | None]


class SqlEditorWidget(Panel):
    """Multi-tab Notepad++-style SQL editor with Ctrl+Space & Ctrl+L completion."""

    def __init__(self, state: StateStore) -> None:
        super().__init__(PanelId.SQL, state)
        self.autocomplete = AutocompletePopup()
        self.vim = VimEngine(state)
        self.vim_nav_mode: bool = False
        self._last_inner: Rect | None = None
        self._last_tab_spans: list[tuple[int, int, int]] = []
        self._last_popup_inner: Rect | None = None
        self._last_popup_scroll: int = 0

    @property
    def title(self) -> str:
        return "[2] SQL │ [4] Inspector"

    def top_left_pills(self) -> Sequence[BorderPill]:
        return (
            BorderPill(hotkey="2", label=" sql", active=True),
            BorderPill(hotkey="4", label=" inspector", active=False),
        )

    def top_right_pills(self) -> Sequence[BorderPill]:
        tab = self._state.active_sql_tab
        dirty = "*" if tab.dirty else ""
        is_vim = self._state.editor_mode == "vim"
        if is_vim:
            if self.vim_nav_mode:
                mode_label = f"NAV{dirty}"
                mode_active = False
            else:
                mode_label = f"{self.vim.mode.value}{dirty}"
                mode_active = self.vim.mode in (
                    VimMode.INSERT,
                    VimMode.VISUAL,
                    VimMode.VISUAL_LINE,
                    VimMode.COMMAND,
                    VimMode.SEARCH,
                )
            engine_pill = BorderPill(hotkey="F9", label=" VIM", active=True)
        else:
            mode_str = (
                "OVR"
                if (self._state.sql_insert_mode and tab.overwrite_mode)
                else ("EDIT" if self._state.sql_insert_mode else "NAV")
            )
            mode_label = f"{mode_str}{dirty}"
            mode_active = self._state.sql_insert_mode
            engine_pill = BorderPill(hotkey="F9", label=" NORMAL", active=False)
        return (
            engine_pill,
            BorderPill(hotkey="", label=mode_label, active=mode_active),
            BorderPill(
                hotkey="",
                label=f"{self._state.active_sql_tab_index + 1}/{len(self._state.sql_tabs)}",
                active=False,
            ),
        )

    def bottom_left_pills(self) -> Sequence[BorderPill]:
        if self._state.editor_mode == "vim":
            return (
                BorderPill(hotkey="^↵", label=" run", active=True),
                BorderPill(hotkey="^Space", label=" complete", active=True),
                BorderPill(hotkey="^L", label=" fields", active=True),
                BorderPill(hotkey=":", label=" cmd", active=True),
                BorderPill(hotkey="i", label=" ins", active=True),
                BorderPill(hotkey="dd", label=" del", active=True),
                BorderPill(hotkey="yyp", label=" dup", active=True),
            )
        return (
            BorderPill(hotkey="^↵", label=" run", active=True),
            BorderPill(hotkey="^Space", label=" complete", active=True),
            BorderPill(hotkey="^L", label=" fields", active=True),
            BorderPill(hotkey="^D", label=" dup", active=True),
            BorderPill(hotkey="^K", label=" del", active=True),
            BorderPill(hotkey="^F", label=" find", active=True),
            BorderPill(hotkey="^H", label=" repl", active=True),
        )

    def bottom_right_pills(self) -> Sequence[BorderPill]:
        tab = self._state.active_sql_tab
        return (
            BorderPill(
                hotkey="",
                label=f"Ln {tab.cursor_row + 1}:{tab.cursor_col + 1}",
                active=False,
            ),
        )

    def scrollbar_metrics(self, inner_height: int) -> tuple[int, int, int] | None:
        tab = self._state.active_sql_tab
        editor_h = max(0, inner_height - 2)
        if editor_h <= 0 or len(tab.lines) <= editor_h:
            return None
        return (tab.scroll_row, editor_h, len(tab.lines))

    # --- Ctrl+Space Smart Autocomplete (SQL Keywords, Tables, Views & Columns) ---

    def trigger_smart_autocomplete(self, lookup_table: TableDetailsLookup) -> str:
        """Context-aware Ctrl+Space completion for SQL keywords, tables, views, and columns."""
        tab = self._state.active_sql_tab
        self._clamp_cursor(tab)

        line = tab.lines[tab.cursor_row]
        prefix_start, alias, prefix = self._extract_word_before_cursor(line, tab.cursor_col)
        text_before_word = self._text_before_position(tab.lines, tab.cursor_row, prefix_start)

        # Case 1: Qualified dot access (e.g. `c.em` or `customers.`) -> ONLY that table's columns
        if alias is not None:
            return self._open_columns_completion(
                lookup_table,
                alias=alias,
                prefix_start=prefix_start,
                prefix=prefix,
                include_tables=False,
                include_keywords=False,
            )

        # Case 2: Start of SQL statement (empty buffer or right after ';') -> SQL statement keywords
        if _STMT_START_RE.search(text_before_word):
            stmt_items = list(_SQL_STMT_KEYWORDS)
            existing = {k.lower() for k, _ in stmt_items}
            for kw, meta in _SQL_CLAUSE_KEYWORDS:
                if kw.lower() not in existing:
                    stmt_items.append((kw, meta))
            return self._present_completion(
                header="SQL Keywords",
                table_name="",
                prefix_start=prefix_start,
                prefix=prefix,
                items=stmt_items,
                column_names=[],
            )

        # Case 3: `ORDER ` or `GROUP ` -> prioritize `BY`
        if _ORDER_GROUP_RE.search(text_before_word):
            return self._present_completion(
                header="SQL Clause",
                table_name="",
                prefix_start=prefix_start,
                prefix=prefix,
                items=[("BY", "CLAUSE")],
                column_names=[],
            )

        # Case 4: `LEFT ` / `INNER ` / `CROSS ` / `RIGHT ` / `OUTER ` -> prioritize `JOIN`
        if _JOIN_MODIFIER_RE.search(text_before_word):
            join_items = [("JOIN", "CLAUSE"), ("OUTER JOIN", "CLAUSE")]
            return self._present_completion(
                header="SQL Clause",
                table_name="",
                prefix_start=prefix_start,
                prefix=prefix,
                items=join_items,
                column_names=[],
            )

        # Case 5: Table clause context (`FROM `, `JOIN `, `UPDATE `, `INTO `) -> Tables & Views
        if _TABLE_CONTEXT_RE.search(text_before_word):
            table_items = self._build_table_items()
            if not table_items:
                self.autocomplete.close()
                return "No tables or views in schema for Ctrl+Space completion."
            return self._present_completion(
                header="Tables & Views",
                table_name="",
                prefix_start=prefix_start,
                prefix=prefix,
                items=table_items,
                column_names=[],
            )

        # Case 6: General SQL context -> Columns + Tables & Views + SQL Keywords/Clauses
        # When directly after `FROM <table> `, prioritize SQL clauses (`WHERE`, `ORDER BY`, `GROUP BY`, `LIMIT`, `JOIN`)
        keywords_first = bool(_AFTER_FROM_TABLE_RE.search(text_before_word))
        return self._open_columns_completion(
            lookup_table,
            alias=None,
            prefix_start=prefix_start,
            prefix=prefix,
            include_tables=True,
            include_keywords=True,
            keywords_first=keywords_first,
        )

    # --- Ctrl+L Current Table Field Resolver (+ `*` expansion) ---

    def trigger_field_autocomplete(self, lookup_table: TableDetailsLookup) -> str:
        """Resolve fields of the current table (Ctrl+L). Also expands `*` under cursor."""
        tab = self._state.active_sql_tab
        self._clamp_cursor(tab)

        line = tab.lines[tab.cursor_row]

        # Bonus: if cursor is on or right after `*`, expand `*` into explicit table column list!
        star_pos: int | None = None
        if tab.cursor_col > 0 and line[tab.cursor_col - 1] == "*":
            star_pos = tab.cursor_col - 1
        elif tab.cursor_col < len(line) and line[tab.cursor_col] == "*":
            star_pos = tab.cursor_col

        if star_pos is not None:
            details = self._resolve_primary_table(lookup_table, tab.text, alias=None)
            if details is not None and details.columns:
                col_list = ", ".join(c.name for c in details.columns)
                tab.push_undo()
                tab.lines[tab.cursor_row] = line[:star_pos] + col_list + line[star_pos + 1 :]
                tab.cursor_col = star_pos + len(col_list)
                tab.clear_selection()
                tab.dirty = True
                self.autocomplete.close()
                return f"Expanded * to {len(details.columns)} fields of '{details.name}'."

        prefix_start, alias, prefix = self._extract_word_before_cursor(line, tab.cursor_col)

        # If cursor is sitting directly on a known table name (e.g. `FROM customers|`),
        # resolve that table's fields without filtering by the table name itself.
        known_tables = {
            obj.name.lower(): obj.name
            for obj in (*self._state.schema_tree.tables, *self._state.schema_tree.views)
        }
        if alias is None and prefix.lower() in known_tables:
            explicit_tbl = known_tables[prefix.lower()]
            details = lookup_table(explicit_tbl)
            if details is not None and details.columns:
                col_items = self._format_column_items(details)
                col_names = [c.name for c in details.columns]
                return self._present_completion(
                    header=f"Fields: {details.name}",
                    table_name=details.name,
                    prefix_start=tab.cursor_col,
                    prefix="",
                    items=col_items,
                    column_names=col_names,
                )

        return self._open_columns_completion(
            lookup_table,
            alias=alias,
            prefix_start=prefix_start,
            prefix=prefix,
            include_tables=False,
        )

    # Backward-compatible alias used by older callers/tests
    def trigger_autocomplete(self, lookup_table: TableDetailsLookup) -> str:
        return self.trigger_field_autocomplete(lookup_table)

    def _open_columns_completion(
        self,
        lookup_table: TableDetailsLookup,
        *,
        alias: str | None,
        prefix_start: int,
        prefix: str,
        include_tables: bool,
        include_keywords: bool = False,
        keywords_first: bool = False,
    ) -> str:
        tab = self._state.active_sql_tab
        details = self._resolve_primary_table(lookup_table, tab.text, alias=alias)

        items: list[tuple[str, str]] = []
        col_names: list[str] = []
        header = "Complete"
        tbl_name = ""

        if include_keywords and keywords_first:
            header = "SQL Clauses & Fields"
            items.extend(_SQL_CLAUSE_KEYWORDS)

        if details is not None and details.columns:
            tbl_name = details.name
            if not (include_keywords and keywords_first):
                if include_tables and include_keywords:
                    header = f"SQL, Fields & Tables ({details.name})"
                elif include_tables:
                    header = f"Fields & Tables ({details.name})"
                else:
                    header = f"Fields: {details.name}"
            col_items = self._format_column_items(details)
            existing = {name.lower() for name, _ in items}
            for col_name, col_meta in col_items:
                if col_name.lower() not in existing:
                    items.append((col_name, col_meta))
                    existing.add(col_name.lower())
            col_names = [c.name for c in details.columns]
        elif include_tables and not (include_keywords and keywords_first):
            header = "SQL & Tables" if include_keywords else "Tables & Views"

        if include_tables:
            existing = {name.lower() for name, _ in items}
            for t_name, t_meta in self._build_table_items():
                if t_name.lower() not in existing:
                    items.append((t_name, t_meta))
                    existing.add(t_name.lower())

        if include_keywords and not keywords_first:
            existing = {name.lower() for name, _ in items}
            for kw, meta in _SQL_CLAUSE_KEYWORDS:
                if kw.lower() not in existing:
                    items.append((kw, meta))
                    existing.add(kw.lower())

        if not items:
            self.autocomplete.close()
            return "No active table or schema objects found for completion."

        return self._present_completion(
            header=header,
            table_name=tbl_name,
            prefix_start=prefix_start,
            prefix=prefix,
            items=items,
            column_names=col_names,
        )

    def _present_completion(
        self,
        *,
        header: str,
        table_name: str,
        prefix_start: int,
        prefix: str,
        items: list[tuple[str, str]],
        column_names: list[str],
    ) -> str:
        self.autocomplete.header_title = header
        self.autocomplete.table_name = table_name
        self.autocomplete.start_col = prefix_start
        self.autocomplete.all_items = list(items)
        self.autocomplete.column_names = list(column_names)
        self.autocomplete.apply_filter(prefix)

        if not self.autocomplete.filtered:
            self.autocomplete.close()
            return f"No completions matching '{prefix}'."

        # Single unambiguous match for a non-empty typed prefix -> insert immediately
        if prefix and len(self.autocomplete.filtered) == 1:
            chosen = self.autocomplete.filtered[0][0]
            self._apply_completion_text(chosen)
            self.autocomplete.close()
            return f"Completed '{chosen}'."

        self.autocomplete.active = True
        if self._state.editor_mode == "vim":
            self.vim.enter_insert(self._state.active_sql_tab)
        else:
            self._state.sql_insert_mode = True
        all_hint = ", Ctrl+A=all fields" if column_names else ""
        return f"{header}: Enter=insert{all_hint}, Esc=cancel."

    def _build_table_items(self) -> list[tuple[str, str]]:
        items: list[tuple[str, str]] = []
        for tbl in self._state.schema_tree.tables:
            cnt = f" ({tbl.row_count}r)" if tbl.row_count is not None else ""
            items.append((tbl.name, f"TABLE{cnt}"))
        for view in self._state.schema_tree.views:
            cnt = f" ({view.row_count}r)" if view.row_count is not None else ""
            items.append((view.name, f"VIEW{cnt}"))
        return items

    @staticmethod
    def _format_column_items(details: TableDetails) -> list[tuple[str, str]]:
        items: list[tuple[str, str]] = []
        for col in details.columns:
            meta = col.col_type or "ANY"
            if col.is_pk:
                meta = f"{meta} PK"
            elif col.notnull:
                meta = f"{meta} NN"
            items.append((col.name, meta))
        return items

    def _resolve_primary_table(
        self,
        lookup_table: TableDetailsLookup,
        sql_text: str,
        *,
        alias: str | None,
    ) -> TableDetails | None:
        target = self._infer_target_table(sql_text, alias)
        if target is not None:
            details = lookup_table(target)
            if details is not None:
                return details
        if alias is None:
            if self._state.selected_table_details is not None:
                return self._state.selected_table_details
            if self._state.grid.source_table is not None:
                return lookup_table(self._state.grid.source_table)
        return None

    def handle_autocomplete_key(self, key: int) -> bool:
        """Handle keystrokes while the autocomplete popup is visible."""
        if not self.autocomplete.active:
            return False

        if key == 27:  # Esc
            self.autocomplete.close()
            return True

        if key in (curses.KEY_DOWN, 9, 14):  # Down / Tab / Ctrl+N
            if self.autocomplete.filtered:
                self.autocomplete.selected_idx = (
                    (self.autocomplete.selected_idx + 1) % len(self.autocomplete.filtered)
                )
            return True

        if key in (curses.KEY_UP, curses.KEY_BTAB, 16):  # Up / Shift-Tab / Ctrl+P
            if self.autocomplete.filtered:
                self.autocomplete.selected_idx = (
                    (self.autocomplete.selected_idx - 1) % len(self.autocomplete.filtered)
                )
            return True

        if key in (13, 10, curses.KEY_ENTER):  # Enter -> accept selected completion
            if self.autocomplete.filtered:
                chosen = self.autocomplete.filtered[self.autocomplete.selected_idx][0]
                self._apply_completion_text(chosen)
            self.autocomplete.close()
            return True

        if key == 1:  # Ctrl+A -> insert all columns comma-separated
            cols = self.autocomplete.column_names or [item[0] for item in self.autocomplete.all_items]
            if cols:
                self._apply_completion_text(", ".join(cols))
            self.autocomplete.close()
            return True

        if key in (curses.KEY_BACKSPACE, 127):
            tab = self._state.active_sql_tab
            if tab.cursor_col > self.autocomplete.start_col:
                tab.push_undo()
                line = tab.lines[tab.cursor_row]
                tab.lines[tab.cursor_row] = line[: tab.cursor_col - 1] + line[tab.cursor_col :]
                tab.cursor_col -= 1
                tab.dirty = True
                new_prefix = tab.lines[tab.cursor_row][self.autocomplete.start_col : tab.cursor_col]
                self.autocomplete.apply_filter(new_prefix)
            else:
                self.autocomplete.close()
            return True

        if 32 <= key <= 126:
            ch = chr(key)
            if ch.isalnum() or ch == "_":
                tab = self._state.active_sql_tab
                tab.push_undo()
                line = tab.lines[tab.cursor_row]
                tab.lines[tab.cursor_row] = line[: tab.cursor_col] + ch + line[tab.cursor_col :]
                tab.cursor_col += 1
                tab.dirty = True
                new_prefix = tab.lines[tab.cursor_row][self.autocomplete.start_col : tab.cursor_col]
                self.autocomplete.apply_filter(new_prefix)
                return True
            self.autocomplete.close()
            return self.handle_insert_key(key)

        self.autocomplete.close()
        return False

    def _apply_completion_text(self, text: str) -> None:
        tab = self._state.active_sql_tab
        tab.push_undo()
        line = tab.lines[tab.cursor_row]
        start = min(self.autocomplete.start_col, len(line))
        end = min(tab.cursor_col, len(line))
        tab.lines[tab.cursor_row] = line[:start] + text + line[end:]
        tab.cursor_col = start + len(text)
        tab.clear_selection()
        tab.dirty = True

    @staticmethod
    def _text_before_position(lines: list[str], row: int, col: int) -> str:
        parts = lines[:row] + [lines[row][:col]]
        return "\n".join(parts)

    @staticmethod
    def _extract_word_before_cursor(line: str, col: int) -> tuple[int, str | None, str]:
        """Return ``(prefix_start_col, optional_table_alias, prefix)`` immediately left of cursor."""
        i = min(col, len(line))
        start = i
        while start > 0 and (line[start - 1].isalnum() or line[start - 1] == "_"):
            start -= 1
        prefix = line[start:i]
        alias: str | None = None
        if start > 0 and line[start - 1] == ".":
            a_end = start - 1
            a_start = a_end
            while a_start > 0 and (line[a_start - 1].isalnum() or line[a_start - 1] == "_"):
                a_start -= 1
            if a_start < a_end:
                alias = line[a_start:a_end]
        return start, alias, prefix

    def _infer_target_table(self, sql_text: str, alias: str | None) -> str | None:
        """Infer target SQLite table from SQL FROM/JOIN/UPDATE/INTO clauses or table alias."""
        known_names = {
            obj.name.lower(): obj.name
            for obj in (*self._state.schema_tree.tables, *self._state.schema_tree.views)
        }
        aliases: dict[str, str] = {}
        last_table: str | None = None

        for match in _TABLE_REF_RE.finditer(sql_text):
            raw_tbl = match.group(1) or match.group(2) or match.group(3)
            raw_alias = match.group(4)
            if not raw_tbl:
                continue
            resolved = known_names.get(raw_tbl.lower(), raw_tbl)
            last_table = resolved
            aliases[resolved.lower()] = resolved
            if raw_alias and raw_alias.upper() not in _SQL_KEYWORDS:
                aliases[raw_alias.lower()] = resolved

        if alias is not None:
            if alias.lower() in aliases:
                return aliases[alias.lower()]
            if alias.lower() in known_names:
                return known_names[alias.lower()]

        if last_table is not None:
            return last_table
        if self._state.selected_table_details is not None:
            return self._state.selected_table_details.name
        return self._state.grid.source_table

    # --- Notepad++ Find / Replace / Go To Line ---

    def find_next(self, query: str, *, start_from_cursor: bool = True) -> bool:
        """Find next case-insensitive occurrence of ``query`` and select it."""
        if not query:
            return False
        self._state.search_query = query
        tab = self._state.active_sql_tab
        self._clamp_cursor(tab)
        needle = query.lower()

        n_lines = len(tab.lines)
        start_row = tab.cursor_row if start_from_cursor else 0
        start_col = tab.cursor_col if start_from_cursor else 0

        for offset in range(n_lines + 1):
            r = (start_row + offset) % n_lines
            line_low = tab.lines[r].lower()
            from_c = start_col if offset == 0 else 0
            pos = line_low.find(needle, from_c)
            if pos != -1:
                tab.cursor_row = r
                tab.selection_anchor = (r, pos)
                tab.cursor_col = pos + len(query)
                return True
        return False

    def replace_all(self, find_text: str, replace_text: str) -> int:
        """Replace all case-insensitive occurrences in the active SQL tab. Returns count."""
        if not find_text:
            return 0
        tab = self._state.active_sql_tab
        pattern = re.compile(re.escape(find_text), re.IGNORECASE)
        total = 0
        new_lines: list[str] = []
        for line in tab.lines:
            replaced, count = pattern.subn(lambda _m: replace_text, line)
            total += count
            new_lines.append(replaced)
        if total > 0:
            tab.push_undo()
            tab.lines = new_lines or [""]
            tab.clear_selection()
            self._clamp_cursor(tab)
            tab.dirty = True
            self._state.search_query = find_text
        return total

    def goto_line(self, line_number: int) -> None:
        """Move cursor to 1-indexed ``line_number`` clamped to buffer bounds."""
        tab = self._state.active_sql_tab
        target = max(0, min(line_number - 1, len(tab.lines) - 1))
        tab.cursor_row = target
        tab.cursor_col = 0
        tab.clear_selection()

    # --- Full Notepad++-style Editing Key Handler ---

    def handle_insert_key(self, key: int) -> bool:
        """Process editing, selection, clipboard, undo/redo, case transform, and line ops."""
        if self.autocomplete.active:
            return self.handle_autocomplete_key(key)

        tab = self._state.active_sql_tab
        self._clamp_cursor(tab)

        # Toggle INS / OVR
        if key == curses.KEY_IC:
            tab.overwrite_mode = not tab.overwrite_mode
            return True

        # F8: toggle manual selection anchor (fallback for terminals without Shift+Arrows)
        if key == curses.KEY_F8:
            if tab.selection_anchor is None:
                tab.selection_anchor = (tab.cursor_row, tab.cursor_col)
                self._state.set_status("Selection mark ON (move cursor to select).")
            else:
                tab.clear_selection()
                self._state.set_status("Selection cleared.")
            return True

        # Ctrl+A: Select All
        if key == 1:
            tab.selection_anchor = (0, 0)
            tab.cursor_row = len(tab.lines) - 1
            tab.cursor_col = len(tab.lines[tab.cursor_row])
            return True

        # Ctrl+C: Copy selection (or current line)
        if key == 3:
            sel = tab.selected_text()
            self._state.clipboard = sel if sel else tab.lines[tab.cursor_row] + "\n"
            self._state.set_status(f"Copied {len(self._state.clipboard)} char(s).")
            return True

        # Ctrl+X: Cut selection (or current line)
        if key == 24:
            tab.push_undo()
            if tab.selection_range() is not None:
                self._state.clipboard = tab.selected_text()
                self._delete_selection(tab)
            else:
                self._state.clipboard = tab.lines[tab.cursor_row] + "\n"
                if len(tab.lines) > 1:
                    tab.lines.pop(tab.cursor_row)
                    tab.cursor_row = min(tab.cursor_row, len(tab.lines) - 1)
                else:
                    tab.lines[0] = ""
                tab.cursor_col = min(tab.cursor_col, len(tab.lines[tab.cursor_row]))
            tab.dirty = True
            self._state.set_status(f"Cut {len(self._state.clipboard)} char(s).")
            return True

        # Ctrl+V: Paste clipboard
        if key == 22:
            if not self._state.clipboard:
                return True
            tab.push_undo()
            if tab.selection_range() is not None:
                self._delete_selection(tab)
            self._insert_text_at_cursor(tab, self._state.clipboard)
            tab.dirty = True
            return True

        # Ctrl+Z / Ctrl+Y: Editor Undo / Redo
        if key == 26:
            if tab.editor_undo():
                self._state.set_status("Editor Undo.")
            return True
        if key == 25:
            if tab.editor_redo():
                self._state.set_status("Editor Redo.")
            return True

        # Ctrl+U / Alt+U: Lowercase / Uppercase selection (Notepad++ case transform)
        if key in (21, KEY_ALT_U):
            self._transform_case(tab, uppercase=(key == KEY_ALT_U))
            return True

        # Ctrl+D: Duplicate selection or current line (Notepad++ signature shortcut)
        if key == 4:
            tab.push_undo()
            bounds = tab.selection_range()
            if bounds is not None:
                sel = tab.selected_text()
                tab.cursor_row, tab.cursor_col = bounds[1]
                tab.clear_selection()
                self._insert_text_at_cursor(tab, sel)
            else:
                cur_line = tab.lines[tab.cursor_row]
                tab.lines.insert(tab.cursor_row + 1, cur_line)
                tab.cursor_row += 1
            tab.dirty = True
            return True

        # Ctrl+K / Alt+D: Delete current line
        if key in (11, KEY_ALT_D):
            tab.push_undo()
            tab.clear_selection()
            if len(tab.lines) > 1:
                tab.lines.pop(tab.cursor_row)
                tab.cursor_row = min(tab.cursor_row, len(tab.lines) - 1)
            else:
                tab.lines[0] = ""
            tab.cursor_col = min(tab.cursor_col, len(tab.lines[tab.cursor_row]))
            tab.dirty = True
            return True

        # Alt+J: Join current line with next line
        if key == KEY_ALT_J:
            VimEngine.join_lines(tab, 1)
            return True

        # Ctrl+/ (31): Toggle SQL comment (-- ) on current or selected lines
        if key == 31:
            self._toggle_line_comment(tab)
            return True

        # Alt+Up / Alt+Down: Move current line up/down
        if key == KEY_ALT_UP:
            if tab.cursor_row > 0:
                tab.push_undo()
                r = tab.cursor_row
                tab.lines[r - 1], tab.lines[r] = tab.lines[r], tab.lines[r - 1]
                tab.cursor_row -= 1
                tab.clear_selection()
                tab.dirty = True
            return True
        if key == KEY_ALT_DOWN:
            if tab.cursor_row + 1 < len(tab.lines):
                tab.push_undo()
                r = tab.cursor_row
                tab.lines[r + 1], tab.lines[r] = tab.lines[r], tab.lines[r + 1]
                tab.cursor_row += 1
                tab.clear_selection()
                tab.dirty = True
            return True

        # Shift+Movement (extend selection)
        shift_moves = {
            KEY_SHIFT_LEFT: (0, -1),
            curses.KEY_SLEFT: (0, -1),
            KEY_SHIFT_RIGHT: (0, 1),
            curses.KEY_SRIGHT: (0, 1),
            KEY_SHIFT_UP: (-1, 0),
            curses.KEY_SR: (-1, 0),
            KEY_SHIFT_DOWN: (1, 0),
            curses.KEY_SF: (1, 0),
        }
        if key in shift_moves:
            if tab.selection_anchor is None:
                tab.selection_anchor = (tab.cursor_row, tab.cursor_col)
            dr, dc = shift_moves[key]
            self._move_cursor(tab, dr, dc)
            return True

        if key in (KEY_SHIFT_HOME, curses.KEY_SHOME):
            if tab.selection_anchor is None:
                tab.selection_anchor = (tab.cursor_row, tab.cursor_col)
            tab.cursor_col = 0
            return True

        if key in (KEY_SHIFT_END, curses.KEY_SEND):
            if tab.selection_anchor is None:
                tab.selection_anchor = (tab.cursor_row, tab.cursor_col)
            tab.cursor_col = len(tab.lines[tab.cursor_row])
            return True

        # Ctrl+Left / Ctrl+Right: word jump
        if key == KEY_CTRL_LEFT:
            tab.clear_selection()
            self._jump_word(tab, -1)
            return True
        if key == KEY_CTRL_RIGHT:
            tab.clear_selection()
            self._jump_word(tab, 1)
            return True

        # Ctrl+Home / Ctrl+End: document boundaries
        if key == KEY_CTRL_HOME:
            tab.clear_selection()
            tab.cursor_row = 0
            tab.cursor_col = 0
            return True
        if key == KEY_CTRL_END:
            tab.clear_selection()
            tab.cursor_row = len(tab.lines) - 1
            tab.cursor_col = len(tab.lines[tab.cursor_row])
            return True

        # Plain navigation (clears selection)
        if key == curses.KEY_LEFT:
            tab.clear_selection()
            self._move_cursor(tab, 0, -1)
            return True
        if key == curses.KEY_RIGHT:
            tab.clear_selection()
            self._move_cursor(tab, 0, 1)
            return True
        if key == curses.KEY_UP:
            tab.clear_selection()
            self._move_cursor(tab, -1, 0)
            return True
        if key == curses.KEY_DOWN:
            tab.clear_selection()
            self._move_cursor(tab, 1, 0)
            return True
        if key == curses.KEY_HOME:
            tab.clear_selection()
            line = tab.lines[tab.cursor_row]
            first_ns = len(line) - len(line.lstrip(" "))
            tab.cursor_col = 0 if tab.cursor_col == first_ns else first_ns
            return True
        if key == curses.KEY_END:
            tab.clear_selection()
            tab.cursor_col = len(tab.lines[tab.cursor_row])
            return True
        if key == curses.KEY_PPAGE:
            tab.clear_selection()
            tab.cursor_row = max(0, tab.cursor_row - 8)
            tab.cursor_col = min(tab.cursor_col, len(tab.lines[tab.cursor_row]))
            return True
        if key == curses.KEY_NPAGE:
            tab.clear_selection()
            tab.cursor_row = min(len(tab.lines) - 1, tab.cursor_row + 8)
            tab.cursor_col = min(tab.cursor_col, len(tab.lines[tab.cursor_row]))
            return True

        # Enter (CR 13 or KEY_ENTER) -> newline with auto-indent
        if key in (13, curses.KEY_ENTER):
            tab.push_undo()
            if tab.selection_range() is not None:
                self._delete_selection(tab)
            line = tab.lines[tab.cursor_row]
            before = line[: tab.cursor_col]
            after = line[tab.cursor_col :]
            indent = " " * (len(before) - len(before.lstrip(" ")))
            tab.lines[tab.cursor_row] = before
            tab.lines.insert(tab.cursor_row + 1, indent + after)
            tab.cursor_row += 1
            tab.cursor_col = len(indent)
            tab.dirty = True
            return True

        # Backspace
        if key in (curses.KEY_BACKSPACE, 127):
            tab.push_undo()
            if tab.selection_range() is not None:
                self._delete_selection(tab)
            elif tab.cursor_col > 0:
                line = tab.lines[tab.cursor_row]
                tab.lines[tab.cursor_row] = line[: tab.cursor_col - 1] + line[tab.cursor_col :]
                tab.cursor_col -= 1
            elif tab.cursor_row > 0:
                prev_len = len(tab.lines[tab.cursor_row - 1])
                tab.lines[tab.cursor_row - 1] += tab.lines.pop(tab.cursor_row)
                tab.cursor_row -= 1
                tab.cursor_col = prev_len
            tab.dirty = True
            return True

        # Delete forward
        if key == curses.KEY_DC:
            tab.push_undo()
            if tab.selection_range() is not None:
                self._delete_selection(tab)
            else:
                line = tab.lines[tab.cursor_row]
                if tab.cursor_col < len(line):
                    tab.lines[tab.cursor_row] = line[: tab.cursor_col] + line[tab.cursor_col + 1 :]
                elif tab.cursor_row + 1 < len(tab.lines):
                    tab.lines[tab.cursor_row] += tab.lines.pop(tab.cursor_row + 1)
            tab.dirty = True
            return True

        # Tab / Shift-Tab: Indent / Unindent (supports multi-line selections)
        if key == 9:
            self._indent_lines(tab, unindent=False)
            return True
        if key == curses.KEY_BTAB:
            self._indent_lines(tab, unindent=True)
            return True

        # Printable ASCII characters
        if 32 <= key <= 126:
            ch = chr(key)
            tab.push_undo()
            if tab.selection_range() is not None:
                self._delete_selection(tab)
            line = tab.lines[tab.cursor_row]
            if tab.overwrite_mode and tab.cursor_col < len(line):
                tab.lines[tab.cursor_row] = (
                    line[: tab.cursor_col] + ch + line[tab.cursor_col + 1 :]
                )
            else:
                tab.lines[tab.cursor_row] = line[: tab.cursor_col] + ch + line[tab.cursor_col :]
            tab.cursor_col += 1
            tab.dirty = True
            return True

        return False

    # --- Internal Editing Helpers ---

    def _transform_case(self, tab: SqlTabState, *, uppercase: bool) -> None:
        bounds = tab.selection_range()
        if bounds is not None:
            sel = tab.selected_text()
            transformed = sel.upper() if uppercase else sel.lower()
            if transformed == sel:
                return
            tab.push_undo()
            self._delete_selection(tab)
            start = (tab.cursor_row, tab.cursor_col)
            self._insert_text_at_cursor(tab, transformed)
            tab.selection_anchor = start
            tab.dirty = True
            return
        # No selection: transform identifier under cursor
        line = tab.lines[tab.cursor_row]
        col = tab.cursor_col
        s = col
        while s > 0 and (line[s - 1].isalnum() or line[s - 1] == "_"):
            s -= 1
        e = col
        while e < len(line) and (line[e].isalnum() or line[e] == "_"):
            e += 1
        if s < e:
            word = line[s:e]
            transformed = word.upper() if uppercase else word.lower()
            if transformed != word:
                tab.push_undo()
                tab.lines[tab.cursor_row] = line[:s] + transformed + line[e:]
                tab.dirty = True

    @staticmethod
    def _move_cursor(tab: SqlTabState, dr: int, dc: int) -> None:
        if dc < 0:
            if tab.cursor_col > 0:
                tab.cursor_col -= 1
            elif tab.cursor_row > 0:
                tab.cursor_row -= 1
                tab.cursor_col = len(tab.lines[tab.cursor_row])
        elif dc > 0:
            if tab.cursor_col < len(tab.lines[tab.cursor_row]):
                tab.cursor_col += 1
            elif tab.cursor_row + 1 < len(tab.lines):
                tab.cursor_row += 1
                tab.cursor_col = 0
        if dr < 0 and tab.cursor_row > 0:
            tab.cursor_row -= 1
            tab.cursor_col = min(tab.cursor_col, len(tab.lines[tab.cursor_row]))
        elif dr > 0 and tab.cursor_row + 1 < len(tab.lines):
            tab.cursor_row += 1
            tab.cursor_col = min(tab.cursor_col, len(tab.lines[tab.cursor_row]))

    @staticmethod
    def _jump_word(tab: SqlTabState, direction: int) -> None:
        line = tab.lines[tab.cursor_row]
        col = tab.cursor_col
        if direction < 0:
            if col == 0 and tab.cursor_row > 0:
                tab.cursor_row -= 1
                tab.cursor_col = len(tab.lines[tab.cursor_row])
                return
            while col > 0 and not (line[col - 1].isalnum() or line[col - 1] == "_"):
                col -= 1
            while col > 0 and (line[col - 1].isalnum() or line[col - 1] == "_"):
                col -= 1
            tab.cursor_col = col
        else:
            n = len(line)
            if col >= n and tab.cursor_row + 1 < len(tab.lines):
                tab.cursor_row += 1
                tab.cursor_col = 0
                return
            while col < n and (line[col].isalnum() or line[col] == "_"):
                col += 1
            while col < n and not (line[col].isalnum() or line[col] == "_"):
                col += 1
            tab.cursor_col = col

    @staticmethod
    def _delete_selection(tab: SqlTabState) -> None:
        bounds = tab.selection_range()
        if bounds is None:
            return
        (r1, c1), (r2, c2) = bounds
        if r1 == r2:
            line = tab.lines[r1]
            tab.lines[r1] = line[:c1] + line[c2:]
        else:
            merged = tab.lines[r1][:c1] + tab.lines[r2][c2:]
            tab.lines[r1 : r2 + 1] = [merged]
        tab.cursor_row = r1
        tab.cursor_col = c1
        tab.clear_selection()

    @staticmethod
    def _insert_text_at_cursor(tab: SqlTabState, text: str) -> None:
        chunks = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
        line = tab.lines[tab.cursor_row]
        before = line[: tab.cursor_col]
        after = line[tab.cursor_col :]
        if len(chunks) == 1:
            tab.lines[tab.cursor_row] = before + chunks[0] + after
            tab.cursor_col += len(chunks[0])
            return
        new_slice = [before + chunks[0], *chunks[1:-1], chunks[-1] + after]
        tab.lines[tab.cursor_row : tab.cursor_row + 1] = new_slice
        tab.cursor_row += len(chunks) - 1
        tab.cursor_col = len(chunks[-1])

    @staticmethod
    def _indent_lines(tab: SqlTabState, *, unindent: bool) -> None:
        tab.push_undo()
        bounds = tab.selection_range()
        if bounds is not None and bounds[0][0] != bounds[1][0]:
            r1, r2 = bounds[0][0], bounds[1][0]
            for r in range(r1, r2 + 1):
                if unindent:
                    if tab.lines[r].startswith("  "):
                        tab.lines[r] = tab.lines[r][2:]
                    elif tab.lines[r].startswith(" "):
                        tab.lines[r] = tab.lines[r][1:]
                else:
                    tab.lines[r] = "  " + tab.lines[r]
            tab.cursor_col = min(tab.cursor_col, len(tab.lines[tab.cursor_row]))
        else:
            line = tab.lines[tab.cursor_row]
            if unindent:
                removed = 2 if line.startswith("  ") else (1 if line.startswith(" ") else 0)
                if removed:
                    tab.lines[tab.cursor_row] = line[removed:]
                    tab.cursor_col = max(0, tab.cursor_col - removed)
            else:
                tab.lines[tab.cursor_row] = line[: tab.cursor_col] + "  " + line[tab.cursor_col :]
                tab.cursor_col += 2
        tab.dirty = True

    @staticmethod
    def _toggle_line_comment(tab: SqlTabState) -> None:
        tab.push_undo()
        bounds = tab.selection_range()
        r1, r2 = (
            (bounds[0][0], bounds[1][0])
            if bounds is not None
            else (tab.cursor_row, tab.cursor_row)
        )
        non_empty = [tab.lines[r] for r in range(r1, r2 + 1) if tab.lines[r].strip()]
        all_commented = bool(non_empty) and all(ln.lstrip().startswith("--") for ln in non_empty)
        for r in range(r1, r2 + 1):
            ln = tab.lines[r]
            if all_commented:
                idx = ln.find("--")
                if idx != -1:
                    after = ln[idx + 2 :]
                    if after.startswith(" "):
                        after = after[1:]
                    tab.lines[r] = ln[:idx] + after
            else:
                tab.lines[r] = "-- " + ln
        tab.cursor_col = min(tab.cursor_col, len(tab.lines[tab.cursor_row]))
        tab.dirty = True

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
        self._state.active_sql_tab.set_text(history[idx], mark_dirty=False)

    @staticmethod
    def _clamp_cursor(tab: SqlTabState) -> None:
        if not tab.lines:
            tab.lines = [""]
        tab.cursor_row = max(0, min(tab.cursor_row, len(tab.lines) - 1))
        tab.cursor_col = max(0, min(tab.cursor_col, len(tab.lines[tab.cursor_row])))

    @staticmethod
    def _find_matching_bracket(lines: list[str], row: int, col: int) -> tuple[int, int] | None:
        """Locate matching ``(`` or ``)`` for bracket-matching highlight."""
        if not (0 <= row < len(lines)):
            return None
        line = lines[row]
        if col >= len(line):
            return None
        ch = line[col]
        if ch == "(":
            depth = 0
            for r in range(row, len(lines)):
                start_c = col if r == row else 0
                for c in range(start_c, len(lines[r])):
                    if lines[r][c] == "(":
                        depth += 1
                    elif lines[r][c] == ")":
                        depth -= 1
                        if depth == 0:
                            return (r, c)
        elif ch == ")":
            depth = 0
            for r in range(row, -1, -1):
                end_c = col if r == row else len(lines[r]) - 1
                for c in range(end_c, -1, -1):
                    if lines[r][c] == ")":
                        depth += 1
                    elif lines[r][c] == "(":
                        depth -= 1
                        if depth == 0:
                            return (r, c)
        return None

    # --- Rendering ---

    def accept_autocomplete_index(self, idx: int) -> None:
        """Accept a specific autocomplete item by index (used by mouse click)."""
        if 0 <= idx < len(self.autocomplete.filtered):
            chosen = self.autocomplete.filtered[idx][0]
            self._apply_completion_text(chosen)
        self.autocomplete.close()

    def hit_test(self, y: int, x: int) -> tuple[str, int, int] | None:
        """Map screen coordinates inside SQL editor to popup item, tab index, or code cursor."""
        if self.autocomplete.active and self._last_popup_inner is not None:
            pr = self._last_popup_inner
            if pr.y <= y < pr.bottom and pr.x <= x < pr.right:
                idx = self._last_popup_scroll + (y - pr.y)
                if 0 <= idx < len(self.autocomplete.filtered):
                    return ("popup", idx, 0)

        inner = self._last_inner
        if inner is None or not (inner.y <= y < inner.bottom and inner.x <= x < inner.right):
            return None

        if y == inner.y:
            for tab_idx, x1, x2 in self._last_tab_spans:
                if x1 <= x <= x2:
                    return ("tab", tab_idx, 0)
            return None

        tab = self._state.active_sql_tab
        gutter_w = 4
        line_idx = tab.scroll_row + (y - (inner.y + 1))
        line_idx = max(0, min(line_idx, len(tab.lines) - 1))
        col_idx = tab.scroll_col + max(0, x - (inner.x + gutter_w))
        col_idx = max(0, min(col_idx, len(tab.lines[line_idx])))
        return ("code", line_idx, col_idx)

    def handle_vim_key(self, key: int) -> VimOutcome:
        """Process a keystroke through the Vim modal engine."""
        if self.autocomplete.active:
            if self.handle_autocomplete_key(key):
                return VimOutcome(handled=True)
        return self.vim.handle_key(key, self._state.active_sql_tab)

    def active_selection_bounds(
        self, tab: SqlTabState
    ) -> tuple[tuple[int, int], tuple[int, int]] | None:
        """Return selection bounds, treating Vim charwise VISUAL mode as cursor-inclusive."""
        if self._state.editor_mode == "vim" and self.vim.mode == VimMode.VISUAL:
            if tab.selection_anchor is None:
                return None
            cur = (tab.cursor_row, tab.cursor_col)
            (r1, c1), (r2, c2) = (
                (tab.selection_anchor, cur)
                if tab.selection_anchor <= cur
                else (cur, tab.selection_anchor)
            )
            end_c = min(len(tab.lines[r2]), c2 + 1)
            return ((r1, c1), (r2, end_c))
        return tab.selection_range()

    def execution_sql(self) -> str:
        """Return selected SQL (supporting Vim VISUAL inclusive bounds) or full active buffer."""
        tab = self._state.active_sql_tab
        bounds = self.active_selection_bounds(tab)
        if bounds is not None:
            (r1, c1), (r2, c2) = bounds
            if r1 == r2:
                sel = tab.lines[r1][c1:c2].strip()
            else:
                parts = [tab.lines[r1][c1:], *tab.lines[r1 + 1 : r2], tab.lines[r2][:c2]]
                sel = "\n".join(parts).strip()
            if sel:
                return sel
        return tab.text.strip()

    def _render_content(
        self,
        renderer: SafeRenderer,
        inner: Rect,
        *,
        focused: bool,
    ) -> None:
        self._last_inner = inner
        self._last_tab_spans = []
        self._last_popup_inner = None
        if inner.height < 2:
            return

        # Row 0: SQL tab bar
        cur_x = inner.x
        for i, sql_tab in enumerate(self._state.sql_tabs):
            active = i == self._state.active_sql_tab_index
            dirty_mark = "*" if sql_tab.dirty else ""
            label = f" {sql_tab.title}{dirty_mark} "
            if cur_x + len(label) > inner.right:
                break
            renderer.put_str(
                inner.y,
                cur_x,
                label,
                role=ColorRole.SELECTED if active else ColorRole.MUTED,
                max_width=inner.right - cur_x,
            )
            self._last_tab_spans.append((i, cur_x, cur_x + len(label) - 1))
            cur_x += len(label) + 1

        tab = self._state.active_sql_tab
        self._clamp_cursor(tab)

        # Show internal mode/status bar clearly in Vim mode, NAV mode, or after query execution
        vim_footer = ""
        if self._state.editor_mode == "vim":
            if self.vim_nav_mode:
                vim_footer = "-- SQL NAV --  1-4/Tab/F6:Panels  i/↵:Vim  F9:NORMAL"
            elif self.vim.mode in (VimMode.COMMAND, VimMode.SEARCH):
                vim_footer = self.vim.status_indicator
            elif self.vim.mode == VimMode.INSERT:
                vim_footer = "-- VIM INSERT --  Esc:Vim Cmd  ^↵/F5:Run  F9:NORMAL"
            elif self.vim.mode in (VimMode.VISUAL, VimMode.VISUAL_LINE):
                vim_footer = f"{self.vim.status_indicator}  d/y/c/>/<  ^↵:Run Sel  F9:NORMAL"
            else:
                vim_footer = f"-- VIM {self.vim.mode.value} --  i:Insert  Esc:Nav(1-4)  F6/Tab:Panels  F9:NORMAL"
                if self.vim.count_buf or self.vim.pending:
                    vim_footer = f"{self.vim.status_indicator}  i:Insert  F9:NORMAL"
        elif focused and not self._state.sql_insert_mode:
            vim_footer = "-- SQL NAV --  1-4/Tab/F6:Panels  i/↵:Edit  F9:VIM"

        has_footer = (bool(vim_footer) or bool(tab.last_message)) and inner.height >= 3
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

        sel_bounds = self.active_selection_bounds(tab)
        match_bracket = self._find_matching_bracket(tab.lines, tab.cursor_row, tab.cursor_col)
        search_q = self._state.search_query.lower()

        for offset in range(max(0, editor_h)):
            line_idx = tab.scroll_row + offset
            y = editor_y + offset
            if line_idx >= len(tab.lines):
                renderer.put_str(y, inner.x, "  ~ ", role=ColorRole.MUTED, max_width=gutter_w)
                continue

            is_cur_line = line_idx == tab.cursor_row
            renderer.put_str(
                y,
                inner.x,
                f"{line_idx + 1:>3} ",
                role=ColorRole.TITLE_ACTIVE if (is_cur_line and focused) else ColorRole.MUTED,
                max_width=gutter_w,
                bold=is_cur_line and focused,
            )

            raw_line = tab.lines[line_idx]
            visible = raw_line[tab.scroll_col : tab.scroll_col + text_w]
            self._render_highlighted_line(renderer, y, text_x, visible, text_w)

            # Overlay search matches
            if search_q:
                low = raw_line.lower()
                spos = 0
                while True:
                    found = low.find(search_q, spos)
                    if found == -1:
                        break
                    self._overlay_span(
                        renderer,
                        y,
                        text_x,
                        raw_line,
                        tab.scroll_col,
                        text_w,
                        found,
                        found + len(search_q),
                        ColorRole.SEARCH_MATCH,
                    )
                    spos = found + max(1, len(search_q))

            # Overlay selection highlight
            if sel_bounds is not None:
                (r1, c1), (r2, c2) = sel_bounds
                if r1 <= line_idx <= r2:
                    s_col = c1 if line_idx == r1 else 0
                    e_col = c2 if line_idx == r2 else len(raw_line)
                    self._overlay_span(
                        renderer,
                        y,
                        text_x,
                        raw_line,
                        tab.scroll_col,
                        text_w,
                        s_col,
                        e_col,
                        ColorRole.TEXT_SELECTION,
                    )

            # Overlay matching bracket
            if match_bracket is not None and match_bracket[0] == line_idx:
                bc = match_bracket[1]
                self._overlay_span(
                    renderer,
                    y,
                    text_x,
                    raw_line,
                    tab.scroll_col,
                    text_w,
                    bc,
                    bc + 1,
                    ColorRole.BRACKET_MATCH,
                )

            # Visual cursor
            if focused and is_cur_line:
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

        # Render Ctrl+Space / Ctrl+L autocomplete popup inside editor area if active
        if self.autocomplete.active and editor_h >= 3:
            self._render_autocomplete_popup(renderer, editor_y, editor_h, text_x, text_w, tab)

        if has_footer:
            footer_y = inner.bottom - 1
            if vim_footer:
                vim_role = (
                    ColorRole.TITLE_ACTIVE
                    if self.vim.mode in (VimMode.COMMAND, VimMode.SEARCH)
                    else ColorRole.HOTKEY
                )
                extra = f" │ {tab.last_message}" if (tab.last_message and self.vim.mode not in (VimMode.COMMAND, VimMode.SEARCH)) else ""
                renderer.put_str(
                    footer_y,
                    inner.x,
                    renderer.clip(f"{vim_footer}{extra}", inner.width),
                    role=vim_role,
                    max_width=inner.width,
                    bold=True,
                )
            else:
                sel_len = len(tab.selected_text())
                sel_str = f" │ Sel:{sel_len}" if sel_len > 0 else ""
                pos_str = f"Ln {tab.cursor_row + 1}, Col {tab.cursor_col + 1}{sel_str}"
                msg = f"{pos_str} │ {tab.last_message}" if tab.last_message else pos_str
                renderer.put_str(
                    footer_y,
                    inner.x,
                    renderer.clip(msg, inner.width),
                    role=ColorRole.MUTED,
                    max_width=inner.width,
                )

    def _render_autocomplete_popup(
        self,
        renderer: SafeRenderer,
        editor_y: int,
        editor_h: int,
        text_x: int,
        text_w: int,
        tab: SqlTabState,
    ) -> None:
        items = self.autocomplete.filtered
        max_visible = min(max(1, editor_h - 1), max(1, len(items)), 7)
        popup_h = max_visible + 2
        popup_w = min(max(28, min(46, text_w)), text_w)

        cursor_screen_y = editor_y + (tab.cursor_row - tab.scroll_row)
        cursor_screen_x = text_x + max(0, tab.cursor_col - tab.scroll_col)

        # Prefer placing popup directly below cursor; if tight, place above; else right-aligned
        space_below = (editor_y + editor_h) - (cursor_screen_y + 1)
        space_above = cursor_screen_y - editor_y
        if space_below >= min(3, popup_h):
            popup_h = min(popup_h, space_below)
            py = cursor_screen_y + 1
        elif space_above >= min(3, popup_h):
            popup_h = min(popup_h, space_above)
            py = cursor_screen_y - popup_h
        else:
            py = editor_y
            popup_h = min(popup_h, editor_h)
        px = min(cursor_screen_x, max(text_x, text_x + text_w - popup_w))

        rect = Rect(y=py, x=px, height=popup_h, width=popup_w)
        inner = renderer.draw_titled_box(
            rect,
            self.autocomplete.header_title,
            focused=True,
            border_role=ColorRole.MODAL_BORDER,
            fill_interior=True,
        )
        if inner.is_empty:
            return

        scroll = 0
        if self.autocomplete.selected_idx >= inner.height:
            scroll = self.autocomplete.selected_idx - inner.height + 1
        self._last_popup_inner = inner
        self._last_popup_scroll = scroll

        for i in range(inner.height):
            idx = scroll + i
            if idx >= len(items):
                break
            col_name, meta = items[idx]
            is_sel = idx == self.autocomplete.selected_idx
            avail_name = max(4, inner.width - len(meta) - 2)
            line_txt = f"{renderer.clip(col_name, avail_name):<{avail_name}} {meta}"
            renderer.put_str(
                inner.y + i,
                inner.x,
                renderer.clip(line_txt, inner.width),
                role=ColorRole.POPUP_SELECTED if is_sel else ColorRole.POPUP_BG,
                max_width=inner.width,
                pad_width=inner.width,
            )

    @staticmethod
    def _overlay_span(
        renderer: SafeRenderer,
        y: int,
        text_x: int,
        raw_line: str,
        scroll_col: int,
        text_w: int,
        start_c: int,
        end_c: int,
        role: ColorRole,
    ) -> None:
        vis_s = max(start_c, scroll_col)
        vis_e = min(end_c, scroll_col + text_w, len(raw_line))
        if vis_e <= vis_s:
            return
        snippet = raw_line[vis_s:vis_e]
        renderer.put_str(
            y,
            text_x + (vis_s - scroll_col),
            snippet,
            role=role,
            max_width=vis_e - vis_s,
        )

    @staticmethod
    def _render_highlighted_line(
        renderer: SafeRenderer,
        y: int,
        x: int,
        line: str,
        max_width: int,
    ) -> None:
        """Render a single SQL line with keyword, string, number, and comment highlighting."""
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
            elif token[0].isdigit():
                role = ColorRole.SQL_NUMBER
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
