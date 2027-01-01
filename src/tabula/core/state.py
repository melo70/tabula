"""Centralized reactive UI and session state store (State / Store + Subject)."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any

from tabula.config import AppConfig
from tabula.core.events import (
    GridChangedEvent,
    NotificationEvent,
    PanelFocusEvent,
    QueryExecutedEvent,
    SchemaChangedEvent,
    TableSelectedEvent,
    TransactionChangedEvent,
)
from tabula.core.transactions import RowKey, StagingBuffer
from tabula.db.connection import DbMetrics
from tabula.db.introspection import SchemaObject, SchemaTree, TableDetails
from tabula.db.repository import QueryResult
from tabula.patterns.observer import Subject


class PanelId(Enum):
    """Logical focusable dashboard panels."""

    SCHEMA = "schema"
    SQL = "sql"
    GRID = "grid"
    INSPECTOR = "inspector"


class InspectorTab(Enum):
    """Sub-tabs inside the Structure/DDL Inspector."""

    COLUMNS = "Columns"
    INDEXES = "Indexes"
    FOREIGN_KEYS = "Foreign Keys"
    TRIGGERS = "Triggers"
    DDL = "DDL"


EditorSnapshot = tuple[list[str], int, int]


@dataclass
class SqlTabState:
    """State of a single Notepad++-style SQL editor buffer tab."""

    title: str
    lines: list[str] = field(default_factory=lambda: [""])
    cursor_row: int = 0
    cursor_col: int = 0
    scroll_row: int = 0
    scroll_col: int = 0
    selection_anchor: tuple[int, int] | None = None
    overwrite_mode: bool = False
    dirty: bool = False
    file_path: str | None = None
    undo_stack: list[EditorSnapshot] = field(default_factory=list)
    redo_stack: list[EditorSnapshot] = field(default_factory=list)
    last_message: str = ""
    last_elapsed_ms: float | None = None

    @property
    def text(self) -> str:
        return "\n".join(self.lines)

    def set_text(self, content: str, *, mark_dirty: bool = False) -> None:
        self.lines = content.splitlines() or [""]
        self.cursor_row = min(self.cursor_row, len(self.lines) - 1)
        self.cursor_col = min(self.cursor_col, len(self.lines[self.cursor_row]))
        self.selection_anchor = None
        self.dirty = mark_dirty

    def push_undo(self, max_depth: int = 120) -> None:
        """Record a snapshot before mutating the buffer."""
        self.undo_stack.append((list(self.lines), self.cursor_row, self.cursor_col))
        if len(self.undo_stack) > max_depth:
            self.undo_stack.pop(0)
        self.redo_stack.clear()

    def editor_undo(self) -> bool:
        if not self.undo_stack:
            return False
        self.redo_stack.append((list(self.lines), self.cursor_row, self.cursor_col))
        lines, row, col = self.undo_stack.pop()
        self.lines = lines or [""]
        self.cursor_row = max(0, min(row, len(self.lines) - 1))
        self.cursor_col = max(0, min(col, len(self.lines[self.cursor_row])))
        self.selection_anchor = None
        self.dirty = True
        return True

    def editor_redo(self) -> bool:
        if not self.redo_stack:
            return False
        self.undo_stack.append((list(self.lines), self.cursor_row, self.cursor_col))
        lines, row, col = self.redo_stack.pop()
        self.lines = lines or [""]
        self.cursor_row = max(0, min(row, len(self.lines) - 1))
        self.cursor_col = max(0, min(col, len(self.lines[self.cursor_row])))
        self.selection_anchor = None
        self.dirty = True
        return True

    def clear_selection(self) -> None:
        self.selection_anchor = None

    def selection_range(self) -> tuple[tuple[int, int], tuple[int, int]] | None:
        """Return ordered ``((start_row, start_col), (end_row, end_col))`` or None if empty."""
        if self.selection_anchor is None:
            return None
        cur = (self.cursor_row, self.cursor_col)
        if cur == self.selection_anchor:
            return None
        if self.selection_anchor < cur:
            return (self.selection_anchor, cur)
        return (cur, self.selection_anchor)

    def selected_text(self) -> str:
        """Return the currently selected text slice, or empty string if no selection."""
        bounds = self.selection_range()
        if bounds is None:
            return ""
        (r1, c1), (r2, c2) = bounds
        if r1 == r2:
            return self.lines[r1][c1:c2]
        parts = [self.lines[r1][c1:]]
        for r in range(r1 + 1, r2):
            parts.append(self.lines[r])
        parts.append(self.lines[r2][:c2])
        return "\n".join(parts)

    def execution_sql(self) -> str:
        """Return selected SQL if a selection is active, otherwise the entire buffer."""
        sel = self.selected_text().strip()
        if sel:
            return sel
        return self.text.strip()


@dataclass
class GridState:
    """State of the Data Grid view."""

    source_table: str | None = None
    columns: tuple[str, ...] = ()
    rows: tuple[tuple[Any, ...], ...] = ()
    row_keys: tuple[RowKey | None, ...] = ()
    total_rows: int = 0
    page: int = 0
    page_size: int = 50
    sort_col: str | None = None
    sort_desc: bool = False
    filter_where: str = ""
    is_editable: bool = False
    cursor_row: int = 0
    cursor_col: int = 0
    scroll_row: int = 0
    scroll_col: int = 0
    last_elapsed_ms: float = 0.0

    @property
    def total_pages(self) -> int:
        if self.total_rows <= 0:
            return 1
        return max(1, (self.total_rows + self.page_size - 1) // self.page_size)

    def clamp_cursor(self, total_visible_rows: int) -> None:
        if total_visible_rows <= 0:
            self.cursor_row = 0
        else:
            self.cursor_row = max(0, min(self.cursor_row, total_visible_rows - 1))
        if not self.columns:
            self.cursor_col = 0
        else:
            self.cursor_col = max(0, min(self.cursor_col, len(self.columns) - 1))


class StateStore(Subject):
    """Single source of truth for Tabula UI, schema, grid, editor, and staging state."""

    def __init__(self, config: AppConfig) -> None:
        super().__init__()
        self.config = config
        self.active_panel: PanelId = PanelId.SCHEMA
        self.top_right_panel: PanelId = PanelId.SQL  # SQL or INSPECTOR
        self.zoomed_panel: PanelId | None = None

        self.db_path: str = config.db_path
        self.read_only: bool = config.read_only
        self.theme_name: str = config.theme
        self.editor_mode: str = config.editor_mode if config.editor_mode in ("standard", "vim") else "standard"
        self.show_internal_tables: bool = config.show_internal_tables
        self.db_metrics: DbMetrics = DbMetrics(
            sqlite_version="3.x",
            page_count=0,
            page_size=4096,
            journal_mode="DELETE",
            foreign_keys=False,
        )

        self.schema_tree: SchemaTree = SchemaTree()
        self.selected_object: SchemaObject | None = None
        self.selected_table_details: TableDetails | None = None
        self.table_details_cache: dict[str, TableDetails] = {}

        self.grid: GridState = GridState(page_size=config.page_size)
        self.staging: StagingBuffer = StagingBuffer()

        self.sql_tabs: list[SqlTabState] = [SqlTabState(title="Query 1")]
        self.active_sql_tab_index: int = 0
        self.sql_insert_mode: bool = False
        self.clipboard: str = ""
        self.clipboard_linewise: bool = False
        self.search_query: str = ""
        self.query_history: list[str] = []
        self.query_history_index: int = -1

        self.inspector_tab: InspectorTab = InspectorTab.COLUMNS
        self.inspector_scroll: int = 0

        self.status_message: str = "Ready. Press ? for help, T for themes."
        self.status_level: str = "info"
        self.running: bool = True

    @property
    def active_sql_tab(self) -> SqlTabState:
        return self.sql_tabs[self.active_sql_tab_index]

    def set_active_panel(self, panel: PanelId) -> None:
        """Focus a logical panel, syncing top-right tab, zoom, and immediate SQL edit mode."""
        self.active_panel = panel
        if panel in (PanelId.SQL, PanelId.INSPECTOR):
            self.top_right_panel = panel
        # In standard mode, focusing [2] SQL enters immediate EDIT mode;
        # in Vim mode, focusing [2] SQL enters Vim NORMAL mode (press i/a/o to insert).
        self.sql_insert_mode = (panel == PanelId.SQL) and (self.editor_mode != "vim")
        if self.zoomed_panel is not None:
            self.zoomed_panel = panel
        self.notify(PanelFocusEvent(panel_id=panel.value, zoomed=self.zoomed_panel is not None))

    def cycle_panel(self, reverse: bool = False) -> None:
        order = [PanelId.SCHEMA, PanelId.SQL, PanelId.INSPECTOR, PanelId.GRID]
        idx = order.index(self.active_panel)
        step = -1 if reverse else 1
        self.set_active_panel(order[(idx + step) % len(order)])

    def toggle_zoom(self) -> None:
        if self.zoomed_panel is None:
            self.zoomed_panel = self.active_panel
        else:
            self.zoomed_panel = None
        self.notify(
            PanelFocusEvent(
                panel_id=self.active_panel.value,
                zoomed=self.zoomed_panel is not None,
            )
        )

    def set_schema_tree(self, tree: SchemaTree, reason: str = "refresh") -> None:
        self.schema_tree = tree
        self.table_details_cache.clear()
        self.notify(SchemaChangedEvent(reason=reason))

    def set_selected_object(
        self,
        obj: SchemaObject | None,
        details: TableDetails | None = None,
    ) -> None:
        self.selected_object = obj
        self.selected_table_details = details
        self.inspector_scroll = 0
        if details is not None:
            self.table_details_cache[details.name] = details
        if obj is not None:
            self.notify(TableSelectedEvent(object_name=obj.name, object_type=obj.obj_type))

    def apply_query_result(self, result: QueryResult, *, reset_cursor: bool = True) -> None:
        self.grid.source_table = result.source_table
        self.grid.columns = result.columns
        self.grid.rows = result.rows
        self.grid.row_keys = result.row_keys
        self.grid.total_rows = (
            result.total_rows if result.total_rows is not None else len(result.rows)
        )
        self.grid.is_editable = result.is_editable
        self.grid.last_elapsed_ms = result.elapsed_ms
        if reset_cursor:
            self.grid.cursor_row = 0
            self.grid.cursor_col = 0
            self.grid.scroll_row = 0
            self.grid.scroll_col = 0
        else:
            staged_ins = (
                len(self.staging.get_staged_inserts(result.source_table))
                if result.source_table
                else 0
            )
            self.grid.clamp_cursor(len(result.rows) + staged_ins)
        self.notify(GridChangedEvent(table_name=result.source_table))

    def notify_staging_changed(self, action: str) -> None:
        self.notify(
            TransactionChangedEvent(
                staged_count=self.staging.total_changes,
                action=action,
            )
        )

    def notify_query_executed(self, kind: str, row_count: int, elapsed_ms: float) -> None:
        self.notify(
            QueryExecutedEvent(
                statement_kind=kind,
                row_count=row_count,
                elapsed_ms=elapsed_ms,
            )
        )

    def set_status(self, message: str, level: str = "info") -> None:
        self.status_message = message
        self.status_level = level
        self.notify(NotificationEvent(message=message, level=level))

    # --- SQL editor tab management ---

    def add_sql_tab(self, initial_text: str = "", *, title: str | None = None) -> SqlTabState:
        num = len(self.sql_tabs) + 1
        tab = SqlTabState(title=title or f"Query {num}")
        if initial_text:
            tab.set_text(initial_text)
        self.sql_tabs.append(tab)
        self.active_sql_tab_index = len(self.sql_tabs) - 1
        return tab

    def close_active_sql_tab(self) -> None:
        if len(self.sql_tabs) <= 1:
            self.sql_tabs[0] = SqlTabState(title="Query 1")
            self.active_sql_tab_index = 0
            return
        self.sql_tabs.pop(self.active_sql_tab_index)
        self.active_sql_tab_index = min(self.active_sql_tab_index, len(self.sql_tabs) - 1)

    def switch_sql_tab(self, delta: int) -> None:
        if not self.sql_tabs:
            return
        self.active_sql_tab_index = (self.active_sql_tab_index + delta) % len(self.sql_tabs)

    def record_query_history(self, sql: str) -> None:
        cleaned = sql.strip()
        if not cleaned:
            return
        if not self.query_history or self.query_history[-1] != cleaned:
            self.query_history.append(cleaned)
            if len(self.query_history) > self.config.max_query_history:
                self.query_history.pop(0)
        self.query_history_index = len(self.query_history)

    # --- Inspector tab management ---

    def cycle_inspector_tab(self, delta: int) -> None:
        tabs = list(InspectorTab)
        idx = tabs.index(self.inspector_tab)
        self.inspector_tab = tabs[(idx + delta) % len(tabs)]
        self.inspector_scroll = 0
