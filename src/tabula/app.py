"""Application Controller and curses event loop for Tabula."""

from __future__ import annotations

import curses
import os
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

from tabula.config import AppConfig, ConfigStore
from tabula.core.state import InspectorTab, PanelId, StateStore
from tabula.db.connection import (
    DatabaseLockedError,
    ReadOnlyDatabaseError,
    SQLiteConnection,
    SQLiteError,
)
from tabula.db.introspection import SchemaObject, TableDetails
from tabula.db.repository import SQLiteRepository
from tabula.patterns.command import (
    CommandHistory,
    CommitStagingCommand,
    EditCellCommand,
    EditStagedInsertCellCommand,
    ExecuteSqlCommand,
    InsertRowCommand,
    RemoveStagedInsertCommand,
    RollbackStagingCommand,
    ToggleDeleteRowCommand,
)
from tabula.patterns.factory import ModalFactory, PanelFactory
from tabula.patterns.strategy import (
    CsvExportStrategy,
    ExportStrategyRegistry,
    TsvExportStrategy,
)
from tabula.ui.keymap import (
    KEY_ALT_1,
    KEY_ALT_2,
    KEY_ALT_3,
    KEY_ALT_4,
    KEY_ALT_V,
    KEY_CTRL_ENTER,
    KEY_CTRL_SPACE,
    Action,
    KeyMap,
    decode_escape_sequence,
    normalize_curses_key,
)
from tabula.ui.layout import LayoutEngine, LayoutRects
from tabula.ui.renderer import SafeRenderer
from tabula.ui.theme import ColorRole, Theme, list_themes
from tabula.ui.widgets.base import CompositeWidget
from tabula.ui.widgets.data_grid import DataGridWidget
from tabula.ui.widgets.inspector import InspectorWidget
from tabula.ui.widgets.modal import Modal, ModalResult
from tabula.ui.widgets.schema_tree import SchemaTreeWidget
from tabula.ui.widgets.sql_editor import SqlEditorWidget
from tabula.ui.widgets.status_bar import BottomStatusBarWidget, TopStatusBarWidget
from tabula.ui.widgets.vim_engine import VimMode, VimOutcome

ModalCallback = Callable[[ModalResult], None]


def coerce_cell_value(raw: str | None, *, is_null: bool, col_type: str = "") -> Any:
    """Convert string modal input into a typed SQLite value respecting column affinity."""
    if is_null or raw is None:
        return None
    upper_type = col_type.upper()
    if "INT" in upper_type:
        try:
            return int(raw)
        except ValueError:
            return raw
    if any(tok in upper_type for tok in ("REAL", "FLOA", "DOUB")):
        try:
            return float(raw)
        except ValueError:
            return raw
    return raw


class TabulaApp:
    """Main application controller wiring state, repository, commands, themes, and curses UI."""

    def __init__(
        self,
        config: AppConfig,
        *,
        repository: SQLiteRepository | None = None,
    ) -> None:
        self.config = config
        self.config_store = ConfigStore(config.config_path)
        self.theme = Theme(config.theme, monochrome=config.monochrome)

        if repository is None:
            conn = SQLiteConnection(
                config.db_path,
                read_only=config.read_only,
                timeout=config.busy_timeout_seconds,
                foreign_keys=config.foreign_keys,
                trusted_schema=config.trusted_schema,
            )
            self.repository = SQLiteRepository(conn)
        else:
            self.repository = repository

        self.state = StateStore(config)
        self.history = CommandHistory(max_depth=config.max_undo_depth)
        self.layout_engine = LayoutEngine(config.layout)
        self.keymap = KeyMap()
        self.export_registry = ExportStrategyRegistry()
        if not config.sanitize_csv_formulas:
            self.export_registry.register(CsvExportStrategy(sanitize_formulas=False))
            self.export_registry.register(TsvExportStrategy(sanitize_formulas=False))

        factory = PanelFactory(self.state)
        self.panels = factory.create_all_panels()
        self.schema_widget = cast(SchemaTreeWidget, self.panels[PanelId.SCHEMA])
        self.sql_widget = cast(SqlEditorWidget, self.panels[PanelId.SQL])
        self.grid_widget = cast(DataGridWidget, self.panels[PanelId.GRID])
        self.inspector_widget = cast(InspectorWidget, self.panels[PanelId.INSPECTOR])
        self.top_bar = TopStatusBarWidget(self.state)
        self.bottom_bar = BottomStatusBarWidget(self.state)
        self.bottom_bar.vim_mode_getter = lambda: (
            "NAV" if self.sql_widget.vim_nav_mode else self.sql_widget.vim.mode.value
        )

        self._active_modal: Modal | None = None
        self._modal_callback: ModalCallback | None = None
        self._last_layout: LayoutRects | None = None
        self._last_pill_hitboxes: list[tuple[int, int, int, str, str]] = []
        self._last_grid_click: tuple[float, int, int] | None = None

        self.refresh_schema(auto_select=True)

    @property
    def active_modal(self) -> Modal | None:
        return self._active_modal

    def open_modal(self, modal: Modal, callback: ModalCallback | None = None) -> None:
        self._active_modal = modal
        self._modal_callback = callback

    def close_modal(self) -> None:
        self._active_modal = None
        self._modal_callback = None

    # --- Theme & Editor Mode Switching & Persistence ---

    def apply_theme(self, theme_key: str, *, persist: bool = False) -> None:
        """Apply a built-in theme immediately and optionally persist it to config.json."""
        self.theme.set_theme(theme_key)
        self.state.theme_name = self.theme.name
        if persist:
            try:
                self.config_store.update(theme=self.theme.name)
            except OSError as exc:
                self.state.set_status(
                    f"Theme applied, but failed to save config: {exc}",
                    level="warn",
                )
                return

    def toggle_editor_mode(self, mode: str | None = None, *, persist: bool = False) -> None:
        """Switch SQL editor between NORMAL (Notepad++) and VIM modal editing (F9)."""
        if mode is None:
            new_mode = "vim" if self.state.editor_mode != "vim" else "standard"
        else:
            new_mode = "vim" if mode.lower() == "vim" else "standard"

        self.state.editor_mode = new_mode
        self.sql_widget.autocomplete.close()
        self.sql_widget.vim_nav_mode = False
        if new_mode == "vim":
            self.sql_widget.vim.reset_to_normal(self.state.active_sql_tab)
        else:
            self.sql_widget.vim.reset_to_normal(self.state.active_sql_tab)
            self.state.sql_insert_mode = self.state.active_panel == PanelId.SQL

        if persist:
            try:
                self.config_store.update(editor_mode=new_mode)
            except OSError as exc:
                self.state.set_status(
                    f"Editor mode set to {new_mode.upper()}, but failed to save config: {exc}",
                    level="warn",
                )
                return

        label = (
            "VIM (i:Insert, Esc:Nav, F9:torna a NORMAL)"
            if new_mode == "vim"
            else "NORMAL (Notepad++: ^D dup, ^K del, F9:passa a VIM)"
        )
        self.state.set_status(f"SQL Editor mode: {label}", level="success")

    # --- Data & Schema Loading ---

    def _lookup_table_details(self, table_name: str) -> TableDetails | None:
        cached = self.state.table_details_cache.get(table_name)
        if cached is not None:
            return cached
        obj = self.state.schema_tree.find_object(table_name)
        if obj is None or obj.obj_type not in ("table", "view"):
            return None
        try:
            details = self.repository.get_table_details(obj.name)
            self.state.table_details_cache[obj.name] = details
            return details
        except SQLiteError:
            return None

    def refresh_schema(self, *, auto_select: bool = False) -> None:
        """Reload SQLite schema tree and database metrics."""
        try:
            self.state.db_metrics = self.repository.get_metrics()
            tree = self.repository.load_schema_tree(
                include_internal=self.state.show_internal_tables
            )
            self.state.set_schema_tree(tree, reason="refresh")
            if auto_select and self.state.selected_object is None:
                if tree.tables:
                    self.select_schema_object(tree.tables[0])
                elif tree.views:
                    self.select_schema_object(tree.views[0])
            elif self.state.selected_object is not None:
                still_there = tree.find_object(
                    self.state.selected_object.name,
                    self.state.selected_object.obj_type,
                )
                if still_there is not None:
                    self.select_schema_object(still_there, reload_grid=True, reset_page=False)
        except SQLiteError as exc:
            self._handle_db_error("Schema Refresh Error", exc)

    def select_schema_object(
        self,
        obj: SchemaObject,
        *,
        reload_grid: bool = True,
        reset_page: bool = True,
    ) -> None:
        """Select a schema object, inspect its metadata, and load its grid page if tabular."""
        try:
            if obj.obj_type in ("table", "view"):
                details = self.repository.get_table_details(obj.name)
                self.state.set_selected_object(obj, details)
                if reload_grid:
                    self.state.grid.source_table = obj.name
                    if reset_page:
                        self.state.grid.page = 0
                        self.state.grid.sort_col = None
                        self.state.grid.sort_desc = False
                        self.state.grid.filter_where = ""
                    self.load_active_table_page(reset_cursor=reset_page)
            else:
                self.state.set_selected_object(obj, None)
                self.state.inspector_tab = InspectorTab.DDL
                self.state.set_active_panel(PanelId.INSPECTOR)
                self.state.set_status(f"Inspecting {obj.obj_type} '{obj.name}'.")
        except SQLiteError as exc:
            self._handle_db_error("Inspection Error", exc)

    def load_active_table_page(self, *, reset_cursor: bool = False) -> None:
        """Reload the current page of the active table in the Data Grid."""
        table_name = self.state.grid.source_table
        if table_name is None and self.state.selected_object is not None:
            if self.state.selected_object.obj_type in ("table", "view"):
                table_name = self.state.selected_object.name
        if table_name is None:
            return
        try:
            grid = self.state.grid
            offset = grid.page * grid.page_size
            result = self.repository.fetch_table_page(
                table_name,
                limit=grid.page_size,
                offset=offset,
                order_by=grid.sort_col,
                order_desc=grid.sort_desc,
                where_clause=grid.filter_where or None,
            )
            self.state.apply_query_result(result, reset_cursor=reset_cursor)
            self.state.set_status(
                f"Loaded {table_name} ({len(result.rows)}/{result.total_rows} rows "
                f"in {result.elapsed_ms:.1f}ms)."
            )
        except SQLiteError as exc:
            self._handle_db_error("Query Error", exc)

    # --- Rendering ---

    def render_frame(self, renderer: SafeRenderer) -> None:
        """Render one complete frame with btop cards onto ``renderer``."""
        height, width = renderer.sync_size()
        layout = self.layout_engine.compute(height, width, self.state.zoomed_panel)
        self._last_layout = layout
        renderer.clear()

        self.top_bar.render(renderer, layout.top_bar)
        self.bottom_bar.render(renderer, layout.bottom_bar)

        if layout.too_small:
            limits = self.layout_engine.limits
            msg = (
                f"Terminal too small ({width}x{height}). "
                f"Minimum required: {limits.min_width}x{limits.min_height}."
            )
            hint = "Resize your terminal window or press 'q' to quit."
            cy = max(1, height // 2 - 1)
            renderer.put_str(
                cy,
                max(0, (width - len(msg)) // 2),
                renderer.clip(msg, width),
                role=ColorRole.WARNING,
                max_width=width,
            )
            if cy + 1 < height - 1:
                renderer.put_str(
                    cy + 1,
                    max(0, (width - len(hint)) // 2),
                    renderer.clip(hint, width),
                    role=ColorRole.MUTED,
                    max_width=width,
                )
            renderer.flush()
            return

        # Render unfocused panels first, focused panel last so active border color wins on shared edges
        dashboard = CompositeWidget()
        focused_entry: tuple[PanelId, Any, Any] | None = None
        for panel_id, widget in self.panels.items():
            rect = layout.rect_for_panel(panel_id, self.state.top_right_panel)
            if rect is None or rect.is_empty:
                continue
            if self.state.zoomed_panel is not None and panel_id != self.state.zoomed_panel:
                continue
            is_focused = self.state.active_panel == panel_id and self._active_modal is None
            if is_focused:
                focused_entry = (panel_id, widget, rect)
            else:
                dashboard.add_child(widget, rect, focused=False)

        if focused_entry is not None:
            dashboard.add_child(focused_entry[1], focused_entry[2], focused=True)

        dashboard.render(renderer, layout.top_bar)

        # Stitch closed T-junctions across shared borders (zero gaps)
        layout.render_junctions(
            renderer,
            active_panel=self.state.active_panel,
            modal_open=self._active_modal is not None,
        )

        if self._active_modal is not None:
            self._active_modal.render(renderer, layout)

        self._last_pill_hitboxes = list(renderer.pill_hitboxes)
        renderer.flush()

    # --- Event Dispatch ---

    def handle_mouse(self, y: int, x: int, bstate: int) -> None:
        """Handle mouse left-clicks, double-clicks, and scroll wheel across panels, records, pills, and modals."""
        # Active modal captures all mouse events first
        if self._active_modal is not None:
            result = self._active_modal.handle_mouse(y, x, bstate)
            if result is not None:
                cb = self._modal_callback
                self.close_modal()
                if cb is not None:
                    cb(result)
            return

        is_left = bool(
            bstate
            & (curses.BUTTON1_CLICKED | curses.BUTTON1_PRESSED | curses.BUTTON1_DOUBLE_CLICKED)
        )
        is_double = bool(bstate & curses.BUTTON1_DOUBLE_CLICKED)
        is_wheel_up = bool(bstate & getattr(curses, "BUTTON4_PRESSED", 0))
        is_wheel_down = bool(bstate & getattr(curses, "BUTTON5_PRESSED", 0))

        # Top bar click on Theme badge
        if is_left and self.top_bar.hit_test_theme(y, x):
            self._open_theme_picker()
            return

        # Clickable btop border pills (tabs & action buttons on card borders)
        if is_left and self._handle_pill_click(y, x):
            return

        layout = self._last_layout
        if layout is None or layout.too_small:
            return

        # Determine which visible card contains (y, x)
        clicked_panel: PanelId | None = None
        for pid in (PanelId.SCHEMA, self.state.top_right_panel, PanelId.GRID):
            rect = layout.rect_for_panel(pid, self.state.top_right_panel)
            if rect is not None and not rect.is_empty:
                if self.state.zoomed_panel is not None and pid != self.state.zoomed_panel:
                    continue
                if rect.y <= y < rect.bottom and rect.x <= x < rect.right:
                    clicked_panel = pid
                    break

        if clicked_panel is None:
            return

        if clicked_panel == PanelId.SCHEMA:
            if is_wheel_up:
                self.schema_widget.move_cursor(-3)
                return
            if is_wheel_down:
                self.schema_widget.move_cursor(3)
                return
            if is_left:
                self.state.set_active_panel(PanelId.SCHEMA)
                row_idx = self.schema_widget.hit_test_row(y, x)
                if row_idx is not None:
                    self.schema_widget.set_cursor(row_idx)
                    self._handle_schema_action(Action.ACTIVATE)
            return

        if clicked_panel == PanelId.SQL:
            if is_wheel_up:
                tab = self.state.active_sql_tab
                tab.cursor_row = max(0, tab.cursor_row - 3)
                return
            if is_wheel_down:
                tab = self.state.active_sql_tab
                tab.cursor_row = min(len(tab.lines) - 1, tab.cursor_row + 3)
                return
            if is_left:
                hit = self.sql_widget.hit_test(y, x)
                self.sql_widget.vim_nav_mode = False
                if self.state.active_panel != PanelId.SQL:
                    self.state.set_active_panel(PanelId.SQL)
                    if self.state.editor_mode == "vim":
                        self.sql_widget.vim.reset_to_normal(self.state.active_sql_tab)
                if hit is not None:
                    kind, idx1, idx2 = hit
                    if kind == "popup":
                        self.sql_widget.accept_autocomplete_index(idx1)
                    elif kind == "tab":
                        self.sql_widget.autocomplete.close()
                        self.state.active_sql_tab_index = idx1
                    elif kind == "code":
                        self.sql_widget.autocomplete.close()
                        tab = self.state.active_sql_tab
                        tab.cursor_row = idx1
                        tab.cursor_col = idx2
                        tab.clear_selection()
            return

        if clicked_panel == PanelId.INSPECTOR:
            if is_wheel_up:
                self.inspector_widget.scroll(-3)
                return
            if is_wheel_down:
                self.inspector_widget.scroll(3)
                return
            if is_left:
                self.state.set_active_panel(PanelId.INSPECTOR)
                subtab = self.inspector_widget.hit_test_subtab(y, x)
                if subtab is not None:
                    self.state.inspector_tab = subtab
                    self.state.inspector_scroll = 0
            return

        if clicked_panel == PanelId.GRID:
            if is_wheel_up:
                self.grid_widget.move_cursor(-3, 0)
                return
            if is_wheel_down:
                self.grid_widget.move_cursor(3, 0)
                return
            if is_left:
                self.state.set_active_panel(PanelId.GRID)
                hit = self.grid_widget.hit_test(y, x)
                if hit is not None:
                    kind, idx1, idx2 = hit
                    if kind == "header":
                        self.state.grid.cursor_col = idx1
                        self._cycle_sort_column()
                    elif kind == "cell":
                        now = time.monotonic()
                        same_cell_fast = (
                            self._last_grid_click is not None
                            and self._last_grid_click[1] == idx1
                            and self._last_grid_click[2] == idx2
                            and (now - self._last_grid_click[0]) <= 0.45
                        )
                        self.state.grid.cursor_row = idx1
                        self.state.grid.cursor_col = idx2
                        if is_double or same_cell_fast:
                            self._last_grid_click = None
                            self._handle_grid_action(Action.ACTIVATE)
                        else:
                            self._last_grid_click = (now, idx1, idx2)
            return

    def _handle_pill_click(self, y: int, x: int) -> bool:
        """Execute the action corresponding to a clicked btop border pill."""
        for py, x1, x2, hk, raw_lbl in self._last_pill_hitboxes:
            if y != py or not (x1 <= x <= x2):
                continue
            lbl = raw_lbl.strip().lower()
            if hk == "1" and lbl == "schema":
                self.state.set_active_panel(PanelId.SCHEMA)
                return True
            if hk == "2" and lbl == "sql":
                self.sql_widget.vim_nav_mode = False
                self.state.set_active_panel(PanelId.SQL)
                return True
            if hk == "3" and lbl == "grid":
                self.state.set_active_panel(PanelId.GRID)
                return True
            if hk == "4" and lbl == "inspector":
                self.state.set_active_panel(PanelId.INSPECTOR)
                return True
            if hk == "z" and lbl == "zoom":
                self.state.toggle_zoom()
                return True
            if hk == "v" and lbl == "info":
                self.state.set_active_panel(PanelId.GRID)
                self._open_record_viewer()
                return True
            if hk == "e" and lbl == "edit":
                self.state.set_active_panel(PanelId.GRID)
                self._open_cell_editor()
                return True
            if hk == "a" and lbl == "add":
                self.state.set_active_panel(PanelId.GRID)
                self._stage_new_row()
                return True
            if hk == "d" and lbl == "del":
                self.state.set_active_panel(PanelId.GRID)
                self._toggle_delete_row()
                return True
            if hk == "c" and lbl.startswith("commit"):
                self._open_commit_preview()
                return True
            if hk == "s" and lbl == "sort":
                self.state.set_active_panel(PanelId.GRID)
                self._cycle_sort_column()
                return True
            if hk == "/" and lbl == "filter":
                self.state.set_active_panel(PanelId.GRID)
                self._open_filter_modal()
                return True
            if hk == "x" and lbl == "export":
                self._open_export_modal()
                return True
            if hk == "^↵" and lbl == "run":
                self.state.set_active_panel(PanelId.SQL)
                self._execute_active_sql()
                return True
            if hk in ("V", "F9") and lbl in ("vim", "normal", "std"):
                self.state.set_active_panel(PanelId.SQL)
                self.toggle_editor_mode(persist=False)
                return True
            if hk == "^Space" and lbl == "complete":
                self.state.set_active_panel(PanelId.SQL)
                self._trigger_sql_smart_autocomplete()
                return True
            if hk == "^L" and lbl == "fields":
                self.state.set_active_panel(PanelId.SQL)
                self._trigger_sql_field_autocomplete()
                return True
            if hk == "^D" and lbl == "dup":
                self.state.set_active_panel(PanelId.SQL)
                self.sql_widget.handle_insert_key(4)
                return True
            if hk == "^K" and lbl == "del":
                self.state.set_active_panel(PanelId.SQL)
                self.sql_widget.handle_insert_key(11)
                return True
            if hk == ":" and lbl == "cmd":
                self.state.set_active_panel(PanelId.SQL)
                if self.state.editor_mode == "vim":
                    self.sql_widget.vim.reset_to_normal(self.state.active_sql_tab)
                    self.sql_widget.handle_vim_key(ord(":"))
                return True
            if hk == "i" and lbl == "ins":
                self.state.set_active_panel(PanelId.SQL)
                if self.state.editor_mode == "vim":
                    self.sql_widget.vim.enter_insert(self.state.active_sql_tab)
                return True
            if hk == "dd" and lbl == "del":
                self.state.set_active_panel(PanelId.SQL)
                if self.state.editor_mode == "vim":
                    self.sql_widget.vim.reset_to_normal(self.state.active_sql_tab)
                    self.sql_widget.handle_vim_key(ord("d"))
                    self._apply_vim_outcome(self.sql_widget.handle_vim_key(ord("d")))
                return True
            if hk == "yyp" and lbl == "dup":
                self.state.set_active_panel(PanelId.SQL)
                if self.state.editor_mode == "vim":
                    self.sql_widget.vim.reset_to_normal(self.state.active_sql_tab)
                    self.sql_widget.handle_vim_key(ord("y"))
                    self.sql_widget.handle_vim_key(ord("y"))
                    self._apply_vim_outcome(self.sql_widget.handle_vim_key(ord("p")))
                return True
            if hk == "^F" and lbl == "find":
                self.state.set_active_panel(PanelId.SQL)
                self._open_sql_find()
                return True
            if hk == "^H" and lbl == "repl":
                self.state.set_active_panel(PanelId.SQL)
                self._open_sql_replace()
                return True
            if hk == "↵" and lbl == "open":
                self.state.set_active_panel(PanelId.SCHEMA)
                self._handle_schema_action(Action.ACTIVATE)
                return True
            if hk == "i" and lbl == "int":
                self._handle_schema_action(Action.TOGGLE_INTERNAL_TABLES)
                return True
            if hk == "r" and lbl == "sync":
                self.refresh_schema()
                self.state.set_status("Refreshed schema and active data.")
                return True
            if hk == "I" and lbl == "integrity":
                self._run_integrity_check()
                return True
        return False

    def handle_key(self, key: int) -> None:
        """Process a single curses key code (or decoded synthetic extended key)."""
        if key in (-1, curses.KEY_RESIZE):
            return
        if key == curses.KEY_MOUSE:
            try:
                _, mx, my, _, bstate = curses.getmouse()
            except curses.error:
                return
            self.handle_mouse(my, mx, bstate)
            return

        # Modal captures all input while open
        if self._active_modal is not None:
            result = self._active_modal.handle_key(key)
            if result is not None:
                cb = self._modal_callback
                self.close_modal()
                if cb is not None:
                    cb(result)
            return

        # SQL autocomplete popup captures navigation & typing while open
        if self.state.active_panel == PanelId.SQL and self.sql_widget.autocomplete.active:
            if self.sql_widget.handle_autocomplete_key(key):
                return

        # SQL editor VIM modal mode (unless exited via Esc to SQL NAV)
        if (
            self.state.active_panel == PanelId.SQL
            and self.state.editor_mode == "vim"
            and not self.sql_widget.vim_nav_mode
        ):
            self._handle_sql_vim_key(key)
            return

        # SQL editor standard edit mode (direct Notepad++-style typing + shortcuts)
        if self.state.active_panel == PanelId.SQL and self.state.sql_insert_mode:
            action = self.keymap.resolve(key, PanelId.SQL, sql_insert_mode=True)
            if action == Action.EXIT_EDIT_MODE:
                self.state.sql_insert_mode = False
                self.state.set_status(
                    "SQL NAV — 1-4/Tab/F6:Panels, i/Enter:Edit, F9/V:Std<->Vim, q:Quit."
                )
                return
            if action in (
                Action.FOCUS_SCHEMA,
                Action.FOCUS_SQL,
                Action.FOCUS_GRID,
                Action.FOCUS_INSPECTOR,
                Action.NEXT_PANEL,
                Action.PREV_PANEL,
                Action.TOGGLE_EDITOR_MODE,
                Action.HELP,
                Action.QUIT,
            ):
                self._dispatch_action(action)
                return
            if action == Action.EXECUTE_SQL:
                self._execute_active_sql()
                return
            if action == Action.SQL_AUTOCOMPLETE_SMART:
                self._trigger_sql_smart_autocomplete()
                return
            if action == Action.SQL_AUTOCOMPLETE_FIELDS:
                self._trigger_sql_field_autocomplete()
                return
            if action == Action.SQL_FIND:
                self._open_sql_find()
                return
            if action == Action.SQL_FIND_NEXT:
                self._sql_find_next()
                return
            if action == Action.SQL_REPLACE:
                self._open_sql_replace()
                return
            if action == Action.SQL_GOTO_LINE:
                self._open_sql_goto_line()
                return
            if action == Action.SQL_SAVE_FILE:
                self._open_sql_save()
                return
            if action == Action.SQL_OPEN_FILE:
                self._open_sql_load()
                return
            if action == Action.NEW_TAB:
                self.state.add_sql_tab()
                self.state.set_status(f"Opened {self.state.active_sql_tab.title}.")
                return
            if action == Action.CLOSE_TAB:
                self._request_close_sql_tab()
                return
            if action == Action.PREV_TAB:
                self.state.switch_sql_tab(-1)
                return
            if action == Action.NEXT_TAB:
                self.state.switch_sql_tab(1)
                return
            if action == Action.HISTORY_PREV:
                self.sql_widget.load_history(-1)
                return
            if action == Action.HISTORY_NEXT:
                self.sql_widget.load_history(1)
                return
            self.sql_widget.handle_insert_key(key)
            return

        action = self.keymap.resolve(key, self.state.active_panel, sql_insert_mode=False)
        if action == Action.NOOP:
            return
        self._dispatch_action(action)

    def _dispatch_action(self, action: Action) -> None:
        # Global actions
        if action == Action.QUIT:
            self._request_quit()
            return
        if action == Action.HELP:
            self.open_modal(ModalFactory.create_help())
            return
        if action == Action.OPEN_THEME_PICKER:
            self._open_theme_picker()
            return
        if action == Action.TOGGLE_EDITOR_MODE:
            self.toggle_editor_mode(persist=False)
            return
        if action == Action.FOCUS_SCHEMA:
            self.state.set_active_panel(PanelId.SCHEMA)
            return
        if action == Action.FOCUS_SQL:
            self.sql_widget.vim_nav_mode = False
            self.state.set_active_panel(PanelId.SQL)
            return
        if action == Action.FOCUS_GRID:
            self.state.set_active_panel(PanelId.GRID)
            return
        if action == Action.FOCUS_INSPECTOR:
            self.state.set_active_panel(PanelId.INSPECTOR)
            return
        if action == Action.NEXT_PANEL:
            self.sql_widget.vim_nav_mode = False
            self.state.cycle_panel(reverse=False)
            return
        if action == Action.PREV_PANEL:
            self.sql_widget.vim_nav_mode = False
            self.state.cycle_panel(reverse=True)
            return
        if action == Action.TOGGLE_ZOOM:
            self.state.toggle_zoom()
            return
        if action == Action.REFRESH:
            self.refresh_schema()
            self.state.set_status("Refreshed schema and active data.")
            return
        if action == Action.INTEGRITY_CHECK:
            self._run_integrity_check()
            return
        if action == Action.COMMIT_PREVIEW:
            self._open_commit_preview()
            return
        if action == Action.ROLLBACK_STAGING:
            self._request_rollback()
            return
        if action == Action.UNDO:
            self._perform_undo()
            return
        if action == Action.REDO:
            self._perform_redo()
            return
        if action == Action.EXPORT:
            self._open_export_modal()
            return
        if action == Action.EXECUTE_SQL:
            self._execute_active_sql()
            return

        # Panel-specific dispatch
        panel = self.state.active_panel
        if panel == PanelId.SCHEMA:
            self._handle_schema_action(action)
        elif panel == PanelId.GRID:
            self._handle_grid_action(action)
        elif panel == PanelId.SQL:
            self._handle_sql_normal_action(action)
        elif panel == PanelId.INSPECTOR:
            self._handle_inspector_action(action)

    # --- Panel Handlers ---

    def _handle_schema_action(self, action: Action) -> None:
        if action == Action.UP:
            self.schema_widget.move_cursor(-1)
        elif action == Action.DOWN:
            self.schema_widget.move_cursor(1)
        elif action == Action.PAGE_UP:
            self.schema_widget.move_cursor(-10)
        elif action == Action.PAGE_DOWN:
            self.schema_widget.move_cursor(10)
        elif action == Action.HOME:
            self.schema_widget.jump_home()
        elif action == Action.END:
            self.schema_widget.jump_end()
        elif action == Action.LEFT:
            self.schema_widget.collapse_current()
        elif action == Action.RIGHT:
            self.schema_widget.expand_current()
        elif action == Action.TOGGLE_EXPAND:
            self.schema_widget.toggle_current_category()
        elif action == Action.TOGGLE_INTERNAL_TABLES:
            self.state.show_internal_tables = not self.state.show_internal_tables
            self.refresh_schema()
            flag = "shown" if self.state.show_internal_tables else "hidden"
            self.state.set_status(f"Internal sqlite_* objects {flag}.")
        elif action == Action.ACTIVATE:
            row = self.schema_widget.current_row
            if row is None:
                return
            if row.is_category:
                self.schema_widget.toggle_current_category()
            elif row.obj is not None:
                self.select_schema_object(row.obj)

    def _handle_grid_action(self, action: Action) -> None:
        if action == Action.UP:
            self.grid_widget.move_cursor(-1, 0)
        elif action == Action.DOWN:
            self.grid_widget.move_cursor(1, 0)
        elif action == Action.LEFT:
            self.grid_widget.move_cursor(0, -1)
        elif action == Action.RIGHT:
            self.grid_widget.move_cursor(0, 1)
        elif action == Action.HOME:
            self.grid_widget.jump_home()
        elif action == Action.END:
            self.grid_widget.jump_end()
        elif action == Action.FIRST_COL:
            self.grid_widget.jump_first_col()
        elif action == Action.LAST_COL:
            self.grid_widget.jump_last_col()
        elif action == Action.PAGE_DOWN:
            if self.state.grid.page + 1 < self.state.grid.total_pages:
                self.state.grid.page += 1
                self.load_active_table_page(reset_cursor=True)
        elif action == Action.PAGE_UP:
            if self.state.grid.page > 0:
                self.state.grid.page -= 1
                self.load_active_table_page(reset_cursor=True)
        elif action == Action.VIEW_RECORD:
            self._open_record_viewer()
        elif action == Action.EDIT_CELL:
            self._open_cell_editor()
        elif action == Action.ACTIVATE:
            if self.state.grid.is_editable and not self.state.read_only:
                self._open_cell_editor()
            else:
                self._open_record_viewer()
        elif action == Action.INSERT_ROW:
            self._stage_new_row()
        elif action == Action.DELETE_ROW:
            self._toggle_delete_row()
        elif action == Action.SORT_COLUMN:
            self._cycle_sort_column()
        elif action == Action.FILTER_WHERE:
            self._open_filter_modal()
        elif action == Action.CLEAR_FILTER:
            if self.state.grid.filter_where:
                self.state.grid.filter_where = ""
                self.state.grid.page = 0
                self.load_active_table_page(reset_cursor=True)

    def _handle_sql_normal_action(self, action: Action) -> None:
        if action in (Action.ENTER_EDIT_MODE, Action.ACTIVATE):
            if self.state.editor_mode == "vim":
                self.sql_widget.vim_nav_mode = False
                if action == Action.ENTER_EDIT_MODE:
                    self.sql_widget.vim.enter_insert(self.state.active_sql_tab)
                    self.state.set_status("-- VIM INSERT --  Esc:Normal  F9:Std")
                else:
                    self.sql_widget.vim.reset_to_normal(self.state.active_sql_tab)
                    self.state.set_status("-- VIM NORMAL --  i:Insert  Esc:Nav  F9:Std")
            else:
                self.state.sql_insert_mode = True
                self.state.set_status(
                    "SQL EDIT — ^Enter/F5:Run, ^Space:Complete, ^L:Fields, Esc:Nav, F6:Panel, F9:Vim."
                )
        elif action == Action.SQL_AUTOCOMPLETE_SMART:
            self._trigger_sql_smart_autocomplete()
        elif action == Action.SQL_AUTOCOMPLETE_FIELDS:
            self._trigger_sql_field_autocomplete()
        elif action == Action.SQL_FIND:
            self._open_sql_find()
        elif action == Action.SQL_FIND_NEXT:
            self._sql_find_next()
        elif action == Action.SQL_REPLACE:
            self._open_sql_replace()
        elif action == Action.SQL_GOTO_LINE:
            self._open_sql_goto_line()
        elif action == Action.SQL_SAVE_FILE:
            self._open_sql_save()
        elif action == Action.SQL_OPEN_FILE:
            self._open_sql_load()
        elif action == Action.NEW_TAB:
            self.state.add_sql_tab()
            self.state.set_status(f"Opened {self.state.active_sql_tab.title}.")
        elif action == Action.CLOSE_TAB:
            self._request_close_sql_tab()
        elif action == Action.NEXT_TAB:
            self.state.switch_sql_tab(1)
        elif action == Action.PREV_TAB:
            self.state.switch_sql_tab(-1)
        elif action == Action.HISTORY_PREV:
            self.sql_widget.load_history(-1)
        elif action == Action.HISTORY_NEXT:
            self.sql_widget.load_history(1)
        elif action == Action.UP:
            tab = self.state.active_sql_tab
            tab.cursor_row = max(0, tab.cursor_row - 1)
        elif action == Action.DOWN:
            tab = self.state.active_sql_tab
            tab.cursor_row = min(len(tab.lines) - 1, tab.cursor_row + 1)

    def _handle_inspector_action(self, action: Action) -> None:
        if action == Action.LEFT:
            self.state.cycle_inspector_tab(-1)
        elif action == Action.RIGHT:
            self.state.cycle_inspector_tab(1)
        elif action == Action.UP:
            self.inspector_widget.scroll(-1)
        elif action == Action.DOWN:
            self.inspector_widget.scroll(1)
        elif action == Action.PAGE_UP:
            self.inspector_widget.scroll(-8)
        elif action == Action.PAGE_DOWN:
            self.inspector_widget.scroll(8)
        elif action == Action.HOME:
            self.state.inspector_scroll = 0

    # --- SQL Editor Vim Mode Dispatch ---

    def _handle_sql_vim_key(self, key: int) -> None:
        vim = self.sql_widget.vim
        tab = self.state.active_sql_tab

        # Global panel jumps & editor-mode switch always work inside Vim mode
        alt_panels = {
            KEY_ALT_1: PanelId.SCHEMA,
            KEY_ALT_2: PanelId.SQL,
            KEY_ALT_3: PanelId.GRID,
            KEY_ALT_4: PanelId.INSPECTOR,
        }
        if key in alt_panels:
            vim.reset_to_normal(tab)
            self.sql_widget.vim_nav_mode = False
            self.state.set_active_panel(alt_panels[key])
            return

        if key == curses.KEY_F6:
            vim.reset_to_normal(tab)
            self.sql_widget.vim_nav_mode = False
            self.state.cycle_panel(reverse=False)
            return

        if key in (curses.KEY_F9, KEY_ALT_V):
            self.toggle_editor_mode(persist=False)
            return

        if key == 17:  # Ctrl+Q always quits cleanly
            self._request_quit()
            return

        if key == curses.KEY_F1:
            self.open_modal(ModalFactory.create_help())
            return

        # Execution & completion shortcuts work seamlessly in Vim NORMAL, VISUAL, and INSERT modes
        # Note: with curses.nonl(), Enter sends 13 (\r) while Ctrl+Enter / Ctrl+J sends KEY_CTRL_ENTER or 10 (\n)
        if vim.mode not in (VimMode.COMMAND, VimMode.SEARCH):
            if key in (KEY_CTRL_ENTER, 10, curses.KEY_F5):
                self._execute_active_sql()
                return
            if key in (0, KEY_CTRL_SPACE):
                self._trigger_sql_smart_autocomplete()
                return
            if key == 12:  # Ctrl+L
                self._trigger_sql_field_autocomplete()
                return

        if vim.mode == VimMode.INSERT:
            if key == 27:  # Esc returns to Vim NORMAL mode (stays in SQL panel)
                vim.reset_to_normal(tab)
                self.state.set_status("-- NORMAL --")
                return
            if key == 19:  # Ctrl+S
                self._open_sql_save()
                return
            if key == 15:  # Ctrl+O
                self._open_sql_load()
                return
            self.sql_widget.handle_insert_key(key)
            return

        outcome = self.sql_widget.handle_vim_key(key)
        self._apply_vim_outcome(outcome)

    def _apply_vim_outcome(self, outcome: VimOutcome) -> None:
        if outcome.message:
            self.state.set_status(outcome.message)
        sig = outcome.signal
        if not sig:
            return
        arg = outcome.arg or ""
        if sig == "execute_sql":
            self._execute_active_sql()
        elif sig == "save_file":
            if arg:
                self._save_sql_to_path(arg)
            else:
                self._open_sql_save()
        elif sig == "open_file":
            if arg:
                self._load_sql_from_path(arg)
            else:
                self._open_sql_load()
        elif sig == "close_tab":
            self._request_close_sql_tab()
        elif sig == "new_tab":
            self.state.add_sql_tab()
            self.state.set_status(f"Opened {self.state.active_sql_tab.title}.")
        elif sig == "next_tab":
            self.state.switch_sql_tab(1)
        elif sig == "prev_tab":
            self.state.switch_sql_tab(-1)
        elif sig == "focus_panel":
            try:
                self.state.set_active_panel(PanelId(arg))
            except ValueError:
                pass
        elif sig == "cycle_panel":
            self.state.cycle_panel(reverse=(arg == "prev"))
        elif sig == "set_editor_mode":
            self.toggle_editor_mode(arg, persist=False)
        elif sig == "set_theme":
            try:
                self.apply_theme(arg, persist=True)
                self.state.set_status(f"Theme '{self.theme.display_name}' applied.", level="success")
            except KeyError:
                self.state.set_status(f"Unknown theme: '{arg}'. Press T to pick.", level="warn")
        elif sig == "exit_to_nav":
            self.sql_widget.vim_nav_mode = True
        elif sig == "quit_app":
            self._request_quit()

    def _is_active_db_file(self, candidate: Path) -> bool:
        """Return True if ``candidate`` resolves to the currently opened SQLite database file."""
        db_path = self.state.db_path
        if not db_path or db_path == ":memory:" or db_path.startswith("file:"):
            return False
        try:
            return candidate.expanduser().resolve() == Path(db_path).expanduser().resolve()
        except OSError:
            return False

    def _write_file_safely(
        self,
        path_str: str,
        content: str,
        *,
        error_title: str,
        on_written: Callable[[Path], None],
    ) -> None:
        """Write text safely: block active DB overwrite and confirm before overwriting existing files."""
        out = Path(path_str.strip()).expanduser()
        if self._is_active_db_file(out):
            self.open_modal(
                ModalFactory.create_error(
                    error_title,
                    f"Refusing to overwrite the currently open SQLite database:\n{out}",
                )
            )
            return

        def _do_write() -> None:
            try:
                out.write_text(content, encoding="utf-8")
                on_written(out)
            except OSError as exc:
                self.open_modal(ModalFactory.create_error(error_title, str(exc)))

        if out.exists() or out.is_symlink():
            kind = "symlink" if out.is_symlink() else "file"
            modal = ModalFactory.create_confirm(
                "WARNING — Overwrite Existing File",
                f"Target {kind} already exists:\n{out}\n\nOverwrite it?",
                danger=True,
                default_yes=False,
            )

            def on_confirm(res: ModalResult) -> None:
                if res.confirmed:
                    _do_write()
                else:
                    self.state.set_status("Write cancelled.")

            self.open_modal(modal, on_confirm)
            return

        _do_write()

    @staticmethod
    def _read_sql_file_bounded(src: Path, *, max_bytes: int = 5 * 1024 * 1024) -> str:
        """Read a regular SQL text file with a strict size cap to prevent OOM/FIFO hangs."""
        if not src.exists():
            raise OSError(f"File not found: {src}")
        if not src.is_file():
            raise OSError(f"Refusing to read non-regular file (directory/device/pipe): {src}")
        size = src.stat().st_size
        if size > max_bytes:
            raise OSError(
                f"File '{src.name}' is too large ({size:,} bytes; limit is {max_bytes:,} bytes)."
            )
        return src.read_text(encoding="utf-8")

    def _save_sql_to_path(self, path_str: str) -> None:
        tab = self.state.active_sql_tab

        def on_written(out: Path) -> None:
            tab.file_path = str(out)
            tab.title = out.name
            tab.dirty = False
            self.state.set_status(f"Saved SQL to {out}.", level="success")

        self._write_file_safely(
            path_str,
            tab.text + "\n",
            error_title="Save Failed",
            on_written=on_written,
        )

    def _load_sql_from_path(self, path_str: str) -> None:
        try:
            src = Path(path_str.strip()).expanduser()
            max_bytes = max(1, self.config.max_sql_file_mb) * 1024 * 1024
            content = self._read_sql_file_bounded(src, max_bytes=max_bytes)
            tab = self.state.add_sql_tab(content, title=src.name)
            tab.file_path = str(src)
            tab.dirty = False
            self.state.set_status(f"Opened {src}.", level="success")
        except (OSError, UnicodeDecodeError) as exc:
            self.open_modal(ModalFactory.create_error("Open Failed", str(exc)))

    # --- SQL Editor Notepad++ Actions ---

    def _trigger_sql_smart_autocomplete(self) -> None:
        msg = self.sql_widget.trigger_smart_autocomplete(self._lookup_table_details)
        self.state.set_status(msg)

    def _trigger_sql_field_autocomplete(self) -> None:
        msg = self.sql_widget.trigger_field_autocomplete(self._lookup_table_details)
        self.state.set_status(msg)

    def _open_sql_find(self) -> None:
        modal = ModalFactory.create_find_dialog(self.state.search_query)

        def on_done(res: ModalResult) -> None:
            if not res.confirmed:
                return
            query = res.value or ""
            if not query:
                self.state.search_query = ""
                self.state.set_status("Cleared search highlight.")
                return
            if self.sql_widget.find_next(query, start_from_cursor=True):
                self.state.set_status(f"Found '{query}' (F3 for next).")
            else:
                self.state.set_status(f"Not found: '{query}'.", level="warn")

        self.open_modal(modal, on_done)

    def _sql_find_next(self) -> None:
        if not self.state.search_query:
            self._open_sql_find()
            return
        if self.sql_widget.find_next(self.state.search_query, start_from_cursor=True):
            self.state.set_status(f"Next match for '{self.state.search_query}'.")
        else:
            self.state.set_status(f"No matches for '{self.state.search_query}'.", level="warn")

    def _open_sql_replace(self) -> None:
        modal = ModalFactory.create_replace_dialog(self.state.search_query)

        def on_done(res: ModalResult) -> None:
            if not res.confirmed or not res.value:
                return
            count = self.sql_widget.replace_all(res.value, res.secondary_value or "")
            self.state.set_status(
                f"Replaced {count} occurrence(s) of '{res.value}'.",
                level="success" if count else "info",
            )

        self.open_modal(modal, on_done)

    def _open_sql_goto_line(self) -> None:
        tab = self.state.active_sql_tab
        modal = ModalFactory.create_goto_line_dialog(len(tab.lines))

        def on_done(res: ModalResult) -> None:
            if not res.confirmed or not res.value:
                return
            try:
                line_num = int(res.value.strip())
            except ValueError:
                self.state.set_status("Invalid line number.", level="warn")
                return
            self.sql_widget.goto_line(line_num)
            self.state.set_status(f"Moved to line {self.state.active_sql_tab.cursor_row + 1}.")

        self.open_modal(modal, on_done)

    def _open_sql_save(self) -> None:
        tab = self.state.active_sql_tab
        default_path = tab.file_path or f"{tab.title.lower().replace(' ', '_')}.sql"
        modal = ModalFactory.create_file_path_dialog(
            "Save SQL Buffer",
            "Output .sql file path:",
            default_path,
        )

        def on_done(res: ModalResult) -> None:
            if not res.confirmed or not res.value:
                return
            self._save_sql_to_path(res.value)

        self.open_modal(modal, on_done)

    def _open_sql_load(self) -> None:
        modal = ModalFactory.create_file_path_dialog(
            "Open SQL File",
            "Path to .sql file to load into a tab:",
            "",
        )

        def on_done(res: ModalResult) -> None:
            if not res.confirmed or not res.value:
                return
            self._load_sql_from_path(res.value)

        self.open_modal(modal, on_done)

    def _open_theme_picker(self) -> None:
        palettes = list_themes()
        modal = ModalFactory.create_theme_picker(
            palettes,
            self.theme.name,
            on_preview=lambda key: self.apply_theme(key, persist=False),
        )

        def on_done(res: ModalResult) -> None:
            if res.confirmed and res.selected_option:
                self.apply_theme(res.selected_option, persist=True)
                self.state.set_status(
                    f"Theme '{self.theme.display_name}' saved to {self.config_store.path}.",
                    level="success",
                )
            elif res.selected_option:
                self.apply_theme(res.selected_option, persist=False)
                self.state.set_status("Theme selection cancelled.")

        self.open_modal(modal, on_done)

    # --- Editing, Staging, Commit, SQL, Export Operations ---

    def _open_record_viewer(self) -> None:
        fields = self.grid_widget.current_record_fields()
        if not fields:
            self.state.set_status("No record selected.")
            return
        row_num = self.state.grid.cursor_row + 1
        src = self.state.grid.source_table or "Query Result"
        editable = self.state.grid.is_editable and not self.state.read_only
        modal = ModalFactory.create_record_detail(
            f"Record #{row_num} — {src}",
            fields,
            initial_index=self.state.grid.cursor_col,
            editable=editable,
        )

        def on_done(res: ModalResult) -> None:
            if not res.confirmed or not res.selected_option:
                return
            if res.selected_option == "copy" and res.value is not None:
                self.state.clipboard = res.value
                self.state.set_status(
                    f"Copied field '{res.secondary_value or ''}' ({len(res.value)} chars)."
                )
            elif res.selected_option == "edit" and res.value is not None:
                if res.value in self.state.grid.columns:
                    self.state.grid.cursor_col = self.state.grid.columns.index(res.value)
                self._open_cell_editor()

        self.open_modal(modal, on_done)

    def _require_editable_grid(self) -> bool:
        if self.state.read_only:
            self.state.set_status("Database is opened in READ-ONLY mode.", level="warn")
            return False
        if not self.state.grid.source_table or not self.state.grid.is_editable:
            self.state.set_status(
                "Current grid is read-only (select a writable table to stage edits).",
                level="warn",
            )
            return False
        return True

    def _open_cell_editor(self) -> None:
        if not self._require_editable_grid():
            return
        rv = self.grid_widget.current_row_view()
        col = self.grid_widget.current_column_name()
        table = self.state.grid.source_table
        if rv is None or col is None or table is None:
            return
        orig_val, effective_val = self.grid_widget.current_effective_cell()
        col_type = ""
        details = self._lookup_table_details(table)
        if details is not None:
            table_cols = {c.name: c.col_type for c in details.columns}
            if col not in table_cols:
                self.state.set_status(
                    f"Column '{col}' is a computed expression and cannot be edited directly.",
                    level="warn",
                )
                return
            col_type = table_cols[col]

        modal = ModalFactory.create_cell_editor(table, col, effective_val)

        def on_done(res: ModalResult) -> None:
            if not res.confirmed:
                return
            new_val = coerce_cell_value(res.value, is_null=res.is_null, col_type=col_type)
            if rv.is_staged_insert and rv.staged_insert is not None:
                cmd = EditStagedInsertCellCommand(
                    self.state.staging,
                    rv.staged_insert.temp_id,
                    col,
                    new_val,
                    state=self.state,
                )
            elif rv.row_key is not None:
                cmd = EditCellCommand(
                    self.state.staging,
                    rv.row_key,
                    col,
                    orig_val,
                    new_val,
                    state=self.state,
                )
            else:
                return
            self.history.execute(cmd)
            self.state.set_status(f"Staged edit on {table}.{col}. Press 'c' to preview/commit.")

        self.open_modal(modal, on_done)

    def _stage_new_row(self) -> None:
        if not self._require_editable_grid():
            return
        table = self.state.grid.source_table
        if table is None:
            return
        values: dict[str, Any] = {col: None for col in self.state.grid.columns}
        cmd = InsertRowCommand(self.state.staging, table, values, state=self.state)
        self.history.execute(cmd)
        views = self.grid_widget.build_visible_rows()
        self.state.grid.cursor_row = max(0, len(views) - 1)
        self.state.set_status(f"Staged new row in {table}. Press 'e' to fill cells, 'c' to commit.")

    def _toggle_delete_row(self) -> None:
        if not self._require_editable_grid():
            return
        rv = self.grid_widget.current_row_view()
        if rv is None:
            return
        if rv.is_staged_insert and rv.staged_insert is not None:
            cmd = RemoveStagedInsertCommand(
                self.state.staging,
                rv.staged_insert.temp_id,
                state=self.state,
            )
            self.history.execute(cmd)
            self.state.set_status("Removed staged insert row.")
            return
        if rv.row_key is None:
            return
        orig_row = dict(zip(self.state.grid.columns, rv.raw_values, strict=False))
        toggle_cmd = ToggleDeleteRowCommand(
            self.state.staging,
            rv.row_key,
            orig_row,
            state=self.state,
        )
        self.history.execute(toggle_cmd)
        self.state.set_status("Toggled DELETE staging on selected row.")

    def _cycle_sort_column(self) -> None:
        if not self.state.grid.source_table:
            return
        col = self.grid_widget.current_column_name()
        if col is None:
            return
        grid = self.state.grid
        if grid.sort_col != col:
            grid.sort_col = col
            grid.sort_desc = False
        elif not grid.sort_desc:
            grid.sort_desc = True
        else:
            grid.sort_col = None
            grid.sort_desc = False
        grid.page = 0
        self.load_active_table_page(reset_cursor=True)

    def _open_filter_modal(self) -> None:
        table = self.state.grid.source_table
        if not table:
            self.state.set_status("Select a table or view before applying a WHERE filter.", level="warn")
            return
        modal = ModalFactory.create_filter_input(table, self.state.grid.filter_where)

        def on_done(res: ModalResult) -> None:
            if not res.confirmed:
                return
            self.state.grid.filter_where = (res.value or "").strip()
            self.state.grid.page = 0
            self.load_active_table_page(reset_cursor=True)

        self.open_modal(modal, on_done)

    def _open_commit_preview(self) -> None:
        if self.state.staging.is_empty:
            self.state.set_status("No staged changes to commit.")
            return
        if self.state.read_only:
            self.state.set_status("Cannot commit in READ-ONLY mode.", level="warn")
            return
        preview = self.state.staging.build_commit_preview(self.state.table_details_cache)
        modal = ModalFactory.create_commit_preview(preview)

        def on_done(res: ModalResult) -> None:
            if not res.confirmed:
                self.state.set_status("Commit cancelled; staged changes preserved.")
                return
            try:
                cmd = CommitStagingCommand(self.repository, self.state.staging, state=self.state)
                self.history.execute(cmd)
                self.history.clear()
                self.refresh_schema()
                affected = cmd.result.rows_affected if cmd.result else 0
                elapsed = cmd.result.elapsed_ms if cmd.result else 0.0
                self.state.set_status(
                    f"Committed {affected} row(s) in {elapsed:.1f}ms.",
                    level="success",
                )
            except SQLiteError as exc:
                self._handle_db_error("Commit Failed (Rolled Back)", exc)

        self.open_modal(modal, on_done)

    def _request_rollback(self) -> None:
        if self.state.staging.is_empty:
            self.state.set_status("Staging buffer is already clean.")
            return
        count = self.state.staging.total_changes
        modal = ModalFactory.create_confirm(
            "Rollback Staged Changes",
            f"Discard all {count} staged change(s)? (Undoable with 'u')",
            danger=True,
        )

        def on_done(res: ModalResult) -> None:
            if not res.confirmed:
                return
            cmd = RollbackStagingCommand(self.state.staging, state=self.state)
            self.history.execute(cmd)
            self.state.set_status(f"Rolled back {cmd.discarded_count} staged change(s).")

        self.open_modal(modal, on_done)

    def _perform_undo(self) -> None:
        cmd = self.history.undo()
        if cmd is None:
            self.state.set_status("Nothing to undo.")
        else:
            self.state.set_status(f"Undid: {cmd.description}")

    def _perform_redo(self) -> None:
        cmd = self.history.redo()
        if cmd is None:
            self.state.set_status("Nothing to redo.")
        else:
            self.state.set_status(f"Redid: {cmd.description}")

    def _execute_active_sql(self) -> None:
        tab = self.state.active_sql_tab
        sql = self.sql_widget.execution_sql()
        if not sql:
            self.state.set_status("SQL buffer is empty.", level="warn")
            return
        try:
            cmd = ExecuteSqlCommand(
                self.repository,
                sql,
                state=self.state,
                max_rows=self.config.max_query_rows,
            )
            self.history.execute(cmd)
            res = cmd.result
            assert res is not None
            trunc_note = " (truncated)" if res.truncated else ""
            msg = f"{res.statement_kind.name}: {res.rows_affected} row(s){trunc_note} in {res.elapsed_ms:.1f}ms"
            tab.last_message = msg
            tab.last_elapsed_ms = res.elapsed_ms
            self.state.db_metrics = self.repository.get_metrics()
            self.state.set_status(msg, level="success")
        except SQLiteError as exc:
            tab.last_message = f"ERROR: {exc}"
            self._handle_db_error("SQL Execution Error", exc)

    def _open_export_modal(self) -> None:
        cols, rows = self.grid_widget.export_rows()
        if not cols:
            self.state.set_status("Nothing in Data Grid to export.", level="warn")
            return
        stem = self.state.grid.source_table or "query_result"
        modal = ModalFactory.create_export_dialog(self.export_registry.list_formats(), stem)

        def on_done(res: ModalResult) -> None:
            if not res.confirmed or not res.value or not res.selected_option:
                return
            strategy = self.export_registry.get(res.selected_option)
            payload = strategy.export(cols, rows, table_name=self.state.grid.source_table)

            def on_written(out_path: Path) -> None:
                self.state.set_status(
                    f"Exported {len(rows)} row(s) as {strategy.format_name} to {out_path}.",
                    level="success",
                )

            self._write_file_safely(
                res.value,
                payload,
                error_title="Export Failed",
                on_written=on_written,
            )

        self.open_modal(modal, on_done)

    def _run_integrity_check(self) -> None:
        try:
            lines = self.repository.run_integrity_check()
            self.open_modal(ModalFactory.create_info("PRAGMA integrity_check", lines))
        except SQLiteError as exc:
            self._handle_db_error("Integrity Check Error", exc)

    def _request_close_sql_tab(self) -> None:
        tab = self.state.active_sql_tab
        if tab.dirty and tab.text.strip():
            modal = ModalFactory.create_confirm(
                "WARNING — Unsaved SQL Tab",
                f"SQL tab '{tab.title}' has unsaved changes.\nClose and discard them?",
                danger=True,
                default_yes=False,
            )

            def on_done(res: ModalResult) -> None:
                if res.confirmed:
                    self.state.close_active_sql_tab()
                    self.state.set_status(f"Closed SQL tab '{tab.title}'.")
                else:
                    self.state.set_status("Close tab cancelled.")

            self.open_modal(modal, on_done)
            return
        self.state.close_active_sql_tab()
        self.state.set_status("Closed SQL tab.")

    def _request_quit(self) -> None:
        warnings: list[str] = []
        if not self.state.staging.is_empty:
            ins, upd, dels = self.state.staging.counts_by_kind()
            total = self.state.staging.total_changes
            warnings.append(
                f"• {total} uncommitted database change(s) in staging (+{ins} ~{upd} -{dels})"
            )

        dirty_tabs = [t for t in self.state.sql_tabs if t.dirty and t.text.strip()]
        if dirty_tabs:
            shown = ", ".join(t.title for t in dirty_tabs[:3])
            if len(dirty_tabs) > 3:
                shown += f" (+{len(dirty_tabs) - 3} more)"
            warnings.append(f"• {len(dirty_tabs)} unsaved SQL editor tab(s): {shown}")

        if warnings:
            body = (
                "You have unsaved changes:\n"
                + "\n".join(warnings)
                + "\n\nQuit and discard all unsaved changes?"
            )
            modal = ModalFactory.create_confirm(
                "WARNING — Unsaved Changes",
                body,
                danger=True,
                default_yes=False,
            )
        else:
            modal = ModalFactory.create_confirm(
                "Quit Tabula",
                "Are you sure you want to exit Tabula?",
                danger=False,
                default_yes=False,
            )

        def on_done(res: ModalResult) -> None:
            if res.confirmed:
                self.state.running = False
            else:
                self.state.set_status("Exit cancelled.")

        self.open_modal(modal, on_done)

    def _handle_db_error(self, title: str, exc: SQLiteError) -> None:
        if isinstance(exc, DatabaseLockedError):
            self.state.set_status(str(exc), level="error")
            self.open_modal(
                ModalFactory.create_error(
                    "Database Locked",
                    f"{exc}\n\nRetry after other writers finish or increase --timeout.",
                )
            )
        elif isinstance(exc, ReadOnlyDatabaseError):
            self.state.set_status(str(exc), level="warn")
            self.open_modal(ModalFactory.create_error("Read-Only Database", str(exc)))
        else:
            self.state.set_status(str(exc), level="error")
            self.open_modal(ModalFactory.create_error(title, str(exc)))

    # --- Curses Lifecycle & Extended Key Decoder ---

    @staticmethod
    def _read_key(stdscr: curses.window) -> int:
        """Read a key, decoding terminfo keynames and ANSI sequences (Ctrl+Enter, Ctrl+Space, Alt/Shift/Ctrl)."""
        key = stdscr.getch()
        if key == -1:
            return -1
        if key != 27:
            return normalize_curses_key(key)

        # Short 15ms timeout avoids splitting multi-byte CSI-u/modifyOtherKeys sequences
        stdscr.timeout(15)
        try:
            seq_chars: list[str] = []
            for _ in range(16):
                nxt = stdscr.getch()
                if nxt == -1:
                    break
                if 0 <= nxt <= 127:
                    seq_chars.append(chr(nxt))
                    tail = "".join(seq_chars)
                    decoded = decode_escape_sequence(tail)
                    if decoded is not None:
                        return decoded
                    if nxt in (ord("~"), ord("u")) or (len(seq_chars) >= 2 and chr(nxt).isalpha()):
                        break
        finally:
            stdscr.timeout(-1)

        if not seq_chars:
            return 27  # Plain ESC key
        tail = "".join(seq_chars)
        decoded_final = decode_escape_sequence(tail)
        if decoded_final is not None:
            return decoded_final
        # Ignore unknown CSI/SS3 sequences (e.g. focus events) instead of triggering ESC
        if tail[0] in ("[", "O"):
            return -1
        return 27

    @staticmethod
    def _set_modify_other_keys(enabled: bool) -> None:
        """Enable/disable xterm modifyOtherKeys mode 1 + Kitty CSI-u disambiguate so Ctrl+Enter always works."""
        seq = "\x1b[>4;1m\x1b[>1u" if enabled else "\x1b[<u\x1b[>4;0m"
        try:
            if sys.stdout.isatty():
                sys.stdout.write(seq)
                sys.stdout.flush()
        except OSError:
            pass

    def _curses_main(self, stdscr: curses.window) -> None:
        try:
            curses.curs_set(0)
        except curses.error:
            pass
        try:
            curses.raw()
            curses.nonl()
        except curses.error:
            pass

        stdscr.keypad(True)
        try:
            mouse_mask = (
                curses.BUTTON1_CLICKED
                | curses.BUTTON1_PRESSED
                | curses.BUTTON1_DOUBLE_CLICKED
                | getattr(curses, "BUTTON4_PRESSED", 0)
                | getattr(curses, "BUTTON5_PRESSED", 0)
            )
            curses.mousemask(mouse_mask)
            curses.mouseinterval(220)
        except curses.error:
            pass
        self._set_modify_other_keys(True)
        self.theme.init_curses()
        renderer = SafeRenderer(
            stdscr,
            self.theme,
            ascii_borders=self.config.ascii_borders,
        )

        try:
            while self.state.running:
                self.render_frame(renderer)
                try:
                    key = self._read_key(stdscr)
                except KeyboardInterrupt:
                    self._request_quit()
                    continue
                self.handle_key(key)
        finally:
            self._set_modify_other_keys(False)
            try:
                curses.nl()
                curses.noraw()
            except curses.error:
                pass

    def run(self) -> None:
        """Start the interactive curses application loop."""
        os.environ.setdefault("ESCDELAY", "25")
        try:
            curses.wrapper(self._curses_main)
        finally:
            self.close()

    def close(self) -> None:
        """Release database resources cleanly."""
        self.repository.close()
