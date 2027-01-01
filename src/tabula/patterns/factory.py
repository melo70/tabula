"""Factory Method pattern for creating dashboard panels and modal dialogs."""

from __future__ import annotations

from collections.abc import Sequence

from tabula.core.state import PanelId, StateStore
from tabula.core.transactions import CommitPreview
from tabula.ui.widgets.base import Panel
from tabula.ui.widgets.data_grid import DataGridWidget
from tabula.ui.widgets.inspector import InspectorWidget
from tabula.ui.widgets.modal import (
    CommitPreviewModal,
    ConfirmModal,
    ExportModal,
    InputModal,
    Modal,
    TextModal,
)
from tabula.ui.widgets.schema_tree import SchemaTreeWidget
from tabula.ui.widgets.sql_editor import SqlEditorWidget


class PanelFactory:
    """Factory creating typed dashboard panel instances bound to a StateStore."""

    def __init__(self, state: StateStore) -> None:
        self._state = state

    def create_panel(self, panel_id: PanelId) -> Panel:
        if panel_id == PanelId.SCHEMA:
            return SchemaTreeWidget(self._state)
        if panel_id == PanelId.SQL:
            return SqlEditorWidget(self._state)
        if panel_id == PanelId.GRID:
            return DataGridWidget(self._state)
        if panel_id == PanelId.INSPECTOR:
            return InspectorWidget(self._state)
        raise ValueError(f"Unsupported panel_id: {panel_id}")

    def create_all_panels(self) -> dict[PanelId, Panel]:
        return {pid: self.create_panel(pid) for pid in PanelId}


class ModalFactory:
    """Factory producing consistent modal dialogs across Tabula."""

    @staticmethod
    def create_commit_preview(preview: CommitPreview) -> CommitPreviewModal:
        return CommitPreviewModal(preview)

    @staticmethod
    def create_confirm(title: str, message: str, *, danger: bool = False) -> ConfirmModal:
        return ConfirmModal(title=title, message=message, danger=danger)

    @staticmethod
    def create_cell_editor(
        table_name: str,
        column_name: str,
        current_value: object,
    ) -> InputModal:
        is_null = current_value is None
        initial = "" if is_null else str(current_value)
        return InputModal(
            title=f"Edit Cell: {table_name}.{column_name}",
            prompt=f"Enter new value for {column_name} (Ctrl+N sets NULL):",
            initial_value=initial,
            allow_null=True,
            is_null=is_null,
        )

    @staticmethod
    def create_filter_input(table_name: str, current_filter: str) -> InputModal:
        return InputModal(
            title=f"Filter WHERE: {table_name}",
            prompt="SQLite WHERE expression (empty clears filter):",
            initial_value=current_filter,
            allow_null=False,
        )

    @staticmethod
    def create_export_dialog(formats: Sequence[str], default_stem: str) -> ExportModal:
        return ExportModal(formats=formats, default_stem=default_stem)

    @staticmethod
    def create_error(title: str, message: str) -> Modal:
        return TextModal(title=title, lines=message.splitlines(), is_error=True)

    @staticmethod
    def create_info(title: str, lines: Sequence[str]) -> Modal:
        return TextModal(title=title, lines=lines, is_error=False)

    @staticmethod
    def create_help() -> Modal:
        lines = [
            "TABULA — SQLite Terminal Client (zero-dependency curses)",
            "",
            "Global Navigation:",
            "  1 / 2 / 3 / 4    Focus Schema / SQL / Grid / Inspector",
            "  Tab / Shift-Tab  Cycle panels",
            "  z                Toggle zoom on active panel",
            "  r                Refresh schema & active table",
            "  I                Run PRAGMA integrity_check",
            "  ?                Show this help",
            "  q                Quit (prompts if staged changes exist)",
            "",
            "Schema Tree [1]:",
            "  j/k, Up/Down     Move selection",
            "  Enter            Load table/view into Grid & Inspector",
            "  Space / h / l    Fold / unfold categories",
            "  i                Toggle internal sqlite_* objects",
            "",
            "SQL Editor [2]:",
            "  e / i            Enter INSERT edit mode (Esc returns to NORMAL)",
            "  F5 / Ctrl+R      Execute SQL statement (auto-refreshes schema on DDL)",
            "  t / w            New SQL tab / Close tab",
            "  [ / ]            Previous / Next SQL tab",
            "  p / n            Navigate query history (NORMAL mode)",
            "",
            "Data Grid [3] & Safe Staging:",
            "  h/j/k/l, Arrows  Move cell cursor",
            "  e / Enter        Edit selected cell (staged in memory)",
            "  a                Stage a new INSERT row",
            "  d                Mark / unmark selected row for DELETE",
            "  s                Cycle sort (ASC / DESC / OFF) on current column",
            "  /  and  \\        Set WHERE filter / Clear filter",
            "  n / p            Next / Previous page",
            "  u / U            Undo / Redo staged edit",
            "  c                Open Commit Preview modal (BEGIN IMMEDIATE ... COMMIT)",
            "  R                Rollback all staged changes",
            "  x                Export visible grid (CSV / TSV / JSON / SQL)",
            "",
            "Inspector [4]:",
            "  h/l or [/]       Switch Columns / Indexes / Foreign Keys / Triggers / DDL",
            "  j/k              Scroll details",
        ]
        return TextModal(title="Tabula Keybindings & Help", lines=lines, is_error=False)
