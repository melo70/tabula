"""Factory Method pattern for creating dashboard panels and modal dialogs."""

from __future__ import annotations

from collections.abc import Callable, Sequence

from tabula.core.state import PanelId, StateStore
from tabula.core.transactions import CommitPreview
from tabula.ui.theme import ThemePalette
from tabula.ui.widgets.base import Panel
from tabula.ui.widgets.data_grid import DataGridWidget
from tabula.ui.widgets.inspector import InspectorWidget
from tabula.ui.widgets.modal import (
    CommitPreviewModal,
    ConfirmModal,
    ExportModal,
    InputModal,
    Modal,
    RecordDetailModal,
    ReplaceModal,
    TextModal,
    ThemePickerModal,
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
    def create_find_dialog(current_query: str) -> InputModal:
        return InputModal(
            title="Find in SQL Editor",
            prompt="Search text (case-insensitive; F3 finds next):",
            initial_value=current_query,
            allow_null=False,
        )

    @staticmethod
    def create_replace_dialog(current_query: str) -> ReplaceModal:
        return ReplaceModal(initial_find=current_query)

    @staticmethod
    def create_goto_line_dialog(total_lines: int) -> InputModal:
        return InputModal(
            title="Go to Line",
            prompt=f"Line number (1..{max(1, total_lines)}):",
            initial_value="",
            allow_null=False,
        )

    @staticmethod
    def create_file_path_dialog(title: str, prompt: str, initial_path: str = "") -> InputModal:
        return InputModal(
            title=title,
            prompt=prompt,
            initial_value=initial_path,
            allow_null=False,
        )

    @staticmethod
    def create_theme_picker(
        palettes: Sequence[ThemePalette],
        current_key: str,
        *,
        on_preview: Callable[[str], None] | None = None,
    ) -> ThemePickerModal:
        return ThemePickerModal(palettes, current_key, on_preview=on_preview)

    @staticmethod
    def create_export_dialog(formats: Sequence[str], default_stem: str) -> ExportModal:
        return ExportModal(formats=formats, default_stem=default_stem)

    @staticmethod
    def create_record_detail(
        title: str,
        fields: Sequence[tuple[str, str, str]],
        *,
        initial_index: int = 0,
        editable: bool = False,
    ) -> RecordDetailModal:
        return RecordDetailModal(
            title=title,
            fields=fields,
            initial_index=initial_index,
            editable=editable,
        )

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
            "Global Navigation & Themes:",
            "  1 / 2 / 3 / 4    Focus Schema / SQL / Grid / Inspector",
            "  Tab / Shift-Tab  Cycle panels",
            "  z                Toggle zoom on active panel",
            "  T                Open Theme Picker (23 themes, live preview, saved to config)",
            "  V                Toggle SQL Editor mode: STANDARD (Notepad++) <-> VIM (saved)",
            "  r                Refresh schema & active table",
            "  I                Run PRAGMA integrity_check",
            "  ?                Show this help",
            "  q / Ctrl+Q       Quit (prompts if staged changes exist)",
            "",
            "Schema Tree [1]:",
            "  j/k, Up/Down     Move selection",
            "  Enter            Load table/view into Grid & Inspector",
            "  Space / h / l    Fold / unfold categories",
            "  i                Toggle internal sqlite_* objects",
            "",
            "SQL Editor [2] — STANDARD Mode (Notepad++ — immediately editable on focus):",
            "  Esc / Alt+1..4   Exit to panel navigation / jump directly to panels 1-4",
            "  Ctrl+Enter / F5  Execute selection or current SQL buffer (Ctrl+J / Ctrl+R alias)",
            "  Ctrl+Space       Smart autocomplete for Tables, Views & Columns (context-aware)",
            "  Ctrl+L           Resolve fields of current table (expands '*' to all columns!)",
            "  Shift+Arrows     Select text (or F8 toggle anchor, Ctrl+A Select All)",
            "  Ctrl+C / X / V   Copy / Cut / Paste",
            "  Ctrl+Z / Ctrl+Y  Editor Undo / Redo",
            "  Ctrl+D           Duplicate current line (or active selection)",
            "  Ctrl+K / Alt+D   Delete current line",
            "  Alt+J            Join current line with next line",
            "  Alt+Up / Down    Move current line up / down",
            "  Ctrl+U / Alt+U   Lowercase / Uppercase selection or word",
            "  Ctrl+/           Toggle SQL comment (-- ) on line(s)",
            "  Tab / Shift-Tab  Indent / Unindent (single or multi-line selection)",
            "  Ctrl+Left/Right  Word navigation; Insert toggles INS/OVR",
            "  Ctrl+F / F3      Find text / Find next match",
            "  Ctrl+H / F4      Find & Replace All",
            "  Ctrl+G           Go to line number",
            "  Ctrl+S / Ctrl+O  Save / Open .sql file",
            "  ^N/^W  Alt+←/→   New/Close SQL tab; switch tabs; Alt+P/N query history",
            "",
            "SQL Editor [2] — VIM Mode (toggle with 'V', top 'V vim' pill, or --vim):",
            "  Modes            i I a A o O s S C (Insert) | v V (Visual/Line) | Esc (Normal)",
            "  Motions          h j k l | w b e W B E | 0 ^ $ | gg G <N>G | % | f/F/t/T ; ,",
            "  Counts & Scroll  3j 5dd 2yy | Ctrl+D / Ctrl+U (half-page) | Ctrl+F / Ctrl+B",
            "  Editing          dd D x X dw cw cc | yy Y p P (yyp dup!) | r<ch> J >> << ~ gcc",
            "  Text Objects     diw daw ciw ci' ci\" ci( di( yiw (inner/around word, quotes, parens)",
            "  Undo & Repeat    u (Undo) | Ctrl+R (Redo) | . (Dot repeat last change)",
            "  Search           /pattern ?pattern | n / N (next/prev) | * (word under cursor)",
            "  Ex Commands (:)  :run :w [file] :e <file> :q :qa :tabnew :tabn :tabp :<line>",
            "                   :%s/old/new/g :s/old/new/g :noh :set std :set vim :theme <name>",
            "  SQL & Panels     ^Enter/F5 Run | ^Space Complete | ^L Fields | Tab / ^W h,j,k,l",
            "",
            "Data Grid [3] & Safe Staging:",
            "  h/j/k/l, Arrows  Navigate records & cells (current record fully highlighted)",
            "  0 / $            Jump to first / last column; g / G first / last row",
            "  v / Space        Open full Record Viewer for current row",
            "  e / Enter        Edit selected cell (staged in memory; Ctrl+N = NULL)",
            "  a / d            Stage new INSERT row / Mark or unmark DELETE",
            "  s                Cycle sort (ASC / DESC / OFF) on current column",
            "  /  and  \\        Set WHERE filter / Clear filter",
            "  n / p            Next / Previous page",
            "  u / U            Undo / Redo staged edit",
            "  c / R            Commit Preview modal / Rollback staged changes",
            "  x                Export visible grid (CSV / TSV / JSON / SQL)",
            "",
            "Inspector [4]:",
            "  h/l or [/]       Switch Columns / Indexes / Foreign Keys / Triggers / DDL",
            "  j/k              Scroll details",
        ]
        return TextModal(title="Tabula Keybindings & Help", lines=lines, is_error=False)
