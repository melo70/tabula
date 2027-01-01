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
    HelpModal,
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
    def create_confirm(
        title: str,
        message: str,
        *,
        danger: bool = False,
        default_yes: bool = False,
    ) -> ConfirmModal:
        return ConfirmModal(
            title=title,
            message=message,
            danger=danger,
            default_yes=default_yes,
        )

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
        entries: list[tuple[str, str, bool]] = [
            ("Global Navigation", "Panel focus, themes, and editor mode switching", True),
            ("1 / 2 / 3 / 4", "Focus Schema / SQL / Grid / Inspector (in normal/NAV mode)", False),
            ("F6", "Switch to next panel from ANYWHERE (even inside SQL editing)", False),
            ("Tab / Shift-Tab", "Cycle panels (also works directly in Vim NORMAL mode)", False),
            ("Alt+1 .. Alt+4", "Jump directly to panels 1..4 from any panel or edit mode", False),
            ("F9 / Alt+V", "Toggle SQL Editor mode NORMAL <-> VIM from ANYWHERE", False),
            ("V", "Toggle SQL Editor mode NORMAL <-> VIM (in normal/NAV mode)", False),
            ("z", "Toggle zoom on active panel", False),
            ("T", "Open Theme Picker (23 themes, live preview, saved to config)", False),
            ("r", "Refresh schema and active table", False),
            ("I", "Run PRAGMA integrity_check", False),
            ("? / F1", "Open this navigable help dialog", False),
            ("q / Ctrl+Q", "Quit Tabula (opens confirmation dialog before exiting)", False),
            ("Schema Tree [1]", "Browse tables, views, indexes, and triggers", True),
            ("Up / Down / j / k", "Move selection in schema tree", False),
            ("Enter", "Load table or view into Grid & Inspector", False),
            ("Space / h / l", "Collapse or expand categories", False),
            ("i", "Show or hide internal sqlite_* objects", False),
            ("SQL [2] NORMAL", "Default Notepad++ mode — press F9 anytime to switch to VIM", True),
            ("Esc", "Exit EDIT to SQL NAV mode (then press 1/3/4/Tab/q/V/T)", False),
            ("Ctrl+Enter / F5", "Execute selected SQL or full buffer (also Ctrl+J)", False),
            ("Ctrl+Space", "Smart autocomplete for SQL Keywords, Tables, Views, and Columns", False),
            ("Ctrl+L", "Resolve fields of current table (expands '*' to all columns)", False),
            ("Ctrl+D", "Duplicate current line or active selection", False),
            ("Ctrl+K / Alt+D", "Delete current line", False),
            ("Alt+J", "Join current line with next line", False),
            ("Alt+Up / Alt+Down", "Move current line up or down", False),
            ("Shift+Arrows / F8", "Select text (Ctrl+A selects all)", False),
            ("Ctrl+C / X / V", "Copy / Cut / Paste", False),
            ("Ctrl+Z / Ctrl+Y", "Editor Undo / Redo", False),
            ("Ctrl+U / Alt+U", "Lowercase / Uppercase selection or word under cursor", False),
            ("Ctrl+/", "Toggle SQL line comment (-- ) on current or selected lines", False),
            ("Tab / Shift-Tab", "Indent / Unindent current line or multi-line selection", False),
            ("Ctrl+Left / Right", "Jump by word; Insert toggles INS / OVR", False),
            ("Ctrl+F / F3", "Find text / Find next occurrence", False),
            ("Ctrl+H / F4", "Find and Replace All", False),
            ("Ctrl+G", "Go to line number", False),
            ("Ctrl+S / Ctrl+O", "Save / Open .sql file", False),
            ("Ctrl+N / Ctrl+W", "New / Close SQL tab (Alt+Left/Right switches tabs)", False),
            ("Alt+P / Alt+N", "Browse SQL query history", False),
            ("SQL [2] VIM Mode", "Modal editing — press F9 anytime to return to NORMAL mode", True),
            ("i I a A o O s S C", "Enter Vim INSERT mode (start typing SQL)", False),
            ("Esc (from Insert)", "Return from Vim INSERT / VISUAL / CMD back to Vim NORMAL", False),
            ("Esc (from Normal)", "Exit Vim NORMAL to SQL NAV mode (then 1/3/4/Tab/q/V work)", False),
            ("Tab / F6 / Ctrl+W", "Leave SQL panel directly (Ctrl+W h/j/k/l/w, Alt+1..4)", False),
            ("v / V", "Enter VISUAL (charwise) / VISUAL-LINE mode", False),
            ("h j k l / w b e", "Move cursor by char or word (W B E for WORDs)", False),
            ("0 / ^ / $", "Start of line / First non-blank / End of line", False),
            ("gg / G / <N>G", "First line / Last line / Jump to line N", False),
            ("% / f F t T ; ,", "Matching parenthesis / Find char on line and repeat", False),
            ("3j / 5dd / 2yy", "Numeric count prefixes for motions and operators", False),
            ("Ctrl+D / U / F / B", "Scroll half-page or full-page down / up", False),
            ("dd / D / x / X", "Delete line / to end of line / char under or before cursor", False),
            ("dw / cw / cc", "Delete word / Change word / Change entire line", False),
            ("yy / Y / p / P", "Yank line / Paste after or before (yyp duplicates line)", False),
            ("r<ch> / J / ~", "Replace char / Join lines / Swap case", False),
            (">> / << / gcc", "Indent / Unindent / Toggle SQL comment (-- )", False),
            ("diw ci' ci\" di(", "Text objects (inner/around word, quotes, parentheses)", False),
            ("u / Ctrl+R / .", "Undo / Redo / Repeat last change", False),
            ("/text  ?text  n N", "Forward/backward search, next/prev match (* word under cursor)", False),
            ("run  w  e  q  qa", "Ex commands via colon — run SQL, save, open, close tab, quit", False),
            ("%s/a/b/g  tabnew", "Ex substitute, tabs (tabn/tabp), line jump, noh, theme <k>", False),
            ("set std / set vim", "Switch between Standard and Vim mode via Ex command line", False),
            ("Ctrl+Enter / F5", "Execute SQL or Visual selection (Ctrl+Space/Ctrl+L also work)", False),
            ("Data Grid [3]", "Navigate results, inspect records, stage safe edits", True),
            ("h j k l / Arrows", "Navigate records and cells (full active row highlighted)", False),
            ("0 / $  and  g / G", "First / last column and first / last row", False),
            ("v / Space", "Open navigable vertical-bar Record Viewer (y copy, e edit)", False),
            ("e / F2 / Enter", "Edit selected cell in memory (Ctrl+N sets NULL)", False),
            ("a / d", "Stage new INSERT row / Mark or unmark DELETE", False),
            ("s", "Cycle column sort (ASC / DESC / OFF)", False),
            ("/  and  \\", "Set WHERE filter / Clear filter", False),
            ("n / p / PgDn PgUp", "Next / Previous page", False),
            ("u / U", "Undo / Redo staged grid edit", False),
            ("c / R", "Open Commit Preview modal / Rollback staged changes", False),
            ("x", "Export visible grid (CSV / TSV / JSON / SQL)", False),
            ("Inspector [4]", "PRAGMA schema metadata and DDL", True),
            ("h / l  or  [ / ]", "Switch Columns / Indexes / Foreign Keys / Triggers / DDL", False),
            ("j / k / PgUp PgDn", "Scroll inspector content", False),
        ]
        return HelpModal(title="Tabula Keybindings & Help", entries=entries)
