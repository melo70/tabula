"""btop-styled Data Grid with bicolore rows, data-type color variations, and full record highlight."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from tabula.core.state import PanelId, StateStore
from tabula.core.transactions import RowChangeKind, RowKey, StagedInsert
from tabula.ui.renderer import BorderPill, Rect, SafeRenderer
from tabula.ui.theme import ColorRole
from tabula.ui.widgets.base import Panel


@dataclass(frozen=True)
class GridRowView:
    """Unified view of either a persisted database row or a staged INSERT row."""

    is_staged_insert: bool
    row_key: RowKey | None
    staged_insert: StagedInsert | None
    raw_values: tuple[Any, ...]


class DataGridWidget(Panel):
    """Bottom-right btop-style card showing bicolore, color-coded query results and staged edits."""

    def __init__(self, state: StateStore) -> None:
        super().__init__(PanelId.GRID, state)
        self._last_inner: Rect | None = None
        self._last_col_spans: list[tuple[int, int, int]] = []  # (col_idx, x_start, x_end)

    @property
    def title(self) -> str:
        tbl = self._state.grid.source_table
        if tbl:
            return f"[3] Grid: {tbl}"
        if self._state.grid.columns:
            return "[3] Query Result"
        return "[3] Grid"

    def top_left_pills(self) -> Sequence[BorderPill]:
        grid = self._state.grid
        pills = [BorderPill(hotkey="3", label=" grid", active=True)]
        if grid.source_table:
            pills.append(BorderPill(hotkey="", label=grid.source_table, active=True))
        elif grid.columns:
            pills.append(BorderPill(hotkey="", label="result", active=True))
        if grid.filter_where:
            pills.append(
                BorderPill(
                    hotkey="/",
                    label=f" {grid.filter_where[:18]}",
                    active=True,
                    label_role=ColorRole.WARNING,
                )
            )
        return pills

    def top_right_pills(self) -> Sequence[BorderPill]:
        grid = self._state.grid
        pills: list[BorderPill] = []
        if grid.sort_col:
            arrow = "▼" if grid.sort_desc else "▲"
            pills.append(BorderPill(hotkey="<", label=f" {grid.sort_col} {arrow} >", active=True))
        if grid.total_pages > 1:
            pills.append(BorderPill(hotkey="", label=f"P{grid.page + 1}/{grid.total_pages}", active=False))
        if grid.last_elapsed_ms > 0:
            pills.append(BorderPill(hotkey="", label=f"{grid.last_elapsed_ms:.1f}ms", active=False))
        return pills

    def bottom_left_pills(self) -> Sequence[BorderPill]:
        pills = [
            BorderPill(hotkey="↑↓", label=" select", active=True),
            BorderPill(hotkey="v", label=" info", active=True),
        ]
        if self._state.grid.is_editable and not self._state.read_only:
            staged_count = self._state.staging.total_changes
            commit_lbl = f" commit({staged_count})" if staged_count > 0 else " commit"
            pills.extend(
                [
                    BorderPill(hotkey="e", label=" edit", active=True),
                    BorderPill(hotkey="a", label=" add", active=True),
                    BorderPill(hotkey="d", label=" del", active=True),
                    BorderPill(
                        hotkey="c",
                        label=commit_lbl,
                        active=staged_count > 0,
                        label_role=ColorRole.STATUS_STAGED if staged_count > 0 else None,
                    ),
                ]
            )
        pills.extend(
            [
                BorderPill(hotkey="s", label=" sort", active=True),
                BorderPill(hotkey="/", label=" filter", active=True),
                BorderPill(hotkey="x", label=" export", active=True),
            ]
        )
        return pills

    def bottom_right_pills(self) -> Sequence[BorderPill]:
        views = self.build_visible_rows()
        if not views:
            return (BorderPill(hotkey="", label="0/0", active=False),)
        cur = min(self._state.grid.cursor_row + 1, len(views))
        return (BorderPill(hotkey="", label=f"{cur}/{len(views)}", active=True),)

    def scrollbar_metrics(self, inner_height: int) -> tuple[int, int, int] | None:
        views = self.build_visible_rows()
        rows_h = max(0, inner_height - 1)
        if not views or rows_h <= 0:
            return None
        return (self._state.grid.scroll_row, rows_h, len(views))

    def build_visible_rows(self) -> list[GridRowView]:
        """Combine persisted page rows with any staged INSERT rows for the active table."""
        grid = self._state.grid
        views: list[GridRowView] = []
        for row_vals, rk in zip(grid.rows, grid.row_keys, strict=False):
            views.append(
                GridRowView(
                    is_staged_insert=False,
                    row_key=rk,
                    staged_insert=None,
                    raw_values=row_vals,
                )
            )
        if grid.source_table:
            for ins in self._state.staging.get_staged_inserts(grid.source_table):
                vals = tuple(ins.values.get(col) for col in grid.columns)
                views.append(
                    GridRowView(
                        is_staged_insert=True,
                        row_key=None,
                        staged_insert=ins,
                        raw_values=vals,
                    )
                )
        return views

    def current_row_view(self) -> GridRowView | None:
        views = self.build_visible_rows()
        if not views:
            return None
        self._state.grid.clamp_cursor(len(views))
        return views[self._state.grid.cursor_row]

    def current_column_name(self) -> str | None:
        cols = self._state.grid.columns
        if not cols:
            return None
        idx = max(0, min(self._state.grid.cursor_col, len(cols) - 1))
        return cols[idx]

    def current_effective_cell(self) -> tuple[Any, Any]:
        """Return ``(original_value, effective_value)`` for the currently selected cell."""
        rv = self.current_row_view()
        col = self.current_column_name()
        if rv is None or col is None:
            return None, None
        col_idx = self._state.grid.cursor_col
        orig = rv.raw_values[col_idx] if col_idx < len(rv.raw_values) else None
        if rv.is_staged_insert and rv.staged_insert is not None:
            val = rv.staged_insert.values.get(col)
            return val, val
        if rv.row_key is not None:
            modified, override = self._state.staging.get_cell_override(rv.row_key, col)
            if modified:
                return orig, override
        return orig, orig

    def current_record_fields(self) -> list[tuple[str, str, str]]:
        """Return ``(column_name, formatted_value, stage_tag)`` tuples for RecordDetailModal."""
        rv = self.current_row_view()
        cols = self._state.grid.columns
        if rv is None or not cols:
            return []
        fields: list[tuple[str, str, str]] = []
        for idx, col in enumerate(cols):
            val = rv.raw_values[idx] if idx < len(rv.raw_values) else None
            tag = ""
            if rv.is_staged_insert and rv.staged_insert is not None:
                val = rv.staged_insert.values.get(col)
                tag = " [+]"
            elif rv.row_key is not None:
                modified, override = self._state.staging.get_cell_override(rv.row_key, col)
                if modified:
                    val = override
                    tag = " [~]"
            fields.append((col, _format_cell(val), tag))
        return fields

    def current_record_lines(self) -> list[str]:
        """Format all columns and effective values of the current record as plain lines."""
        fields = self.current_record_fields()
        if not fields:
            return []
        max_col = min(28, max(len(c) for c, _, _ in fields))
        return [f"{col:<{max_col}} │ {val}{tag}" for col, val, tag in fields]

    def hit_test(self, y: int, x: int) -> tuple[str, int, int] | None:
        """Map screen coordinates ``(y, x)`` inside the grid to header or cell indices."""
        inner = self._last_inner
        if inner is None or not (inner.y <= y < inner.bottom and inner.x <= x < inner.right):
            return None

        clicked_col = self._state.grid.cursor_col
        for col_idx, x1, x2 in self._last_col_spans:
            if x1 <= x <= x2:
                clicked_col = col_idx
                break
        else:
            if self._last_col_spans:
                if x < self._last_col_spans[0][1]:
                    clicked_col = self._last_col_spans[0][0]
                elif x > self._last_col_spans[-1][2]:
                    clicked_col = self._last_col_spans[-1][0]

        if y == inner.y:
            for col_idx, x1, x2 in self._last_col_spans:
                if x1 <= x <= x2:
                    return ("header", col_idx, -1)
            return None

        views = self.build_visible_rows()
        row_idx = self._state.grid.scroll_row + (y - (inner.y + 1))
        if 0 <= row_idx < len(views):
            return ("cell", row_idx, clicked_col)
        return None

    def move_cursor(self, drow: int, dcol: int) -> None:
        views = self.build_visible_rows()
        grid = self._state.grid
        if views:
            grid.cursor_row = max(0, min(grid.cursor_row + drow, len(views) - 1))
        else:
            grid.cursor_row = 0
        if grid.columns:
            grid.cursor_col = max(0, min(grid.cursor_col + dcol, len(grid.columns) - 1))
        else:
            grid.cursor_col = 0

    def jump_home(self) -> None:
        self._state.grid.cursor_row = 0

    def jump_end(self) -> None:
        views = self.build_visible_rows()
        if views:
            self._state.grid.cursor_row = len(views) - 1

    def jump_first_col(self) -> None:
        self._state.grid.cursor_col = 0

    def jump_last_col(self) -> None:
        if self._state.grid.columns:
            self._state.grid.cursor_col = len(self._state.grid.columns) - 1

    def export_rows(self) -> tuple[tuple[str, ...], list[tuple[Any, ...]]]:
        """Return visible columns and effective cell values (including staged updates/inserts)."""
        grid = self._state.grid
        views = self.build_visible_rows()
        result_rows: list[tuple[Any, ...]] = []
        for rv in views:
            if not rv.is_staged_insert and rv.row_key is not None:
                if self._state.staging.get_row_status(rv.row_key) == RowChangeKind.DELETE:
                    continue
                effective = []
                for idx, col in enumerate(grid.columns):
                    modified, override = self._state.staging.get_cell_override(rv.row_key, col)
                    effective.append(override if modified else rv.raw_values[idx])
                result_rows.append(tuple(effective))
            else:
                result_rows.append(rv.raw_values)
        return grid.columns, result_rows

    def _compute_col_widths(
        self,
        columns: tuple[str, ...],
        views: list[GridRowView],
    ) -> list[int]:
        min_w = self._state.config.min_col_width
        max_w = self._state.config.max_col_width
        widths: list[int] = [max(min_w, min(max_w, len(col) + 2)) for col in columns]
        sample = views[:100]
        for rv in sample:
            for i, col in enumerate(columns):
                val = rv.raw_values[i] if i < len(rv.raw_values) else None
                if not rv.is_staged_insert and rv.row_key is not None:
                    modified, override = self._state.staging.get_cell_override(rv.row_key, col)
                    if modified:
                        val = override
                cell_len = len(_format_cell(val))
                if cell_len > widths[i]:
                    widths[i] = min(max_w, cell_len)
        return widths

    def _identify_primary_text_col(
        self,
        columns: tuple[str, ...],
        views: list[GridRowView],
    ) -> int:
        """Pick the main label/name column to highlight in btop's signature emerald accent."""
        preferred = ("name", "full_name", "username", "title", "product_name", "customer_name", "sku", "email", "setting_key")
        for idx, col in enumerate(columns):
            if col.lower() in preferred:
                return idx
        # Fallback: first non-numeric string column
        if views:
            sample_row = views[0].raw_values
            for idx, val in enumerate(sample_row):
                if isinstance(val, str):
                    return idx
        return 1 if len(columns) > 1 else 0

    def _render_content(
        self,
        renderer: SafeRenderer,
        inner: Rect,
        *,
        focused: bool,
    ) -> None:
        self._last_inner = inner
        self._last_col_spans = []
        grid = self._state.grid
        if not grid.columns:
            msg = "Select a table in ¹schema or run a query in ²sql (Ctrl+Enter)."
            renderer.put_str(
                inner.y,
                inner.x,
                renderer.clip(msg, inner.width),
                role=ColorRole.MUTED,
                max_width=inner.width,
            )
            return

        views = self.build_visible_rows()
        grid.clamp_cursor(len(views))
        col_widths = self._compute_col_widths(grid.columns, views)
        primary_col_idx = self._identify_primary_text_col(grid.columns, views)

        # Compact 2-char gutter ("▸ ") when clean, expanding to 5-char ("▸[+] ") when staged edits exist
        has_staged_rows = not self._state.staging.is_empty
        gutter_w = 5 if has_staged_rows else 2
        col_gap = 2
        data_x = inner.x + gutter_w
        data_w = max(1, inner.width - gutter_w)

        # Horizontal scroll so active column stays visible
        if grid.cursor_col < grid.scroll_col:
            grid.scroll_col = grid.cursor_col
        while grid.scroll_col < grid.cursor_col:
            used = sum(col_widths[c] + col_gap for c in range(grid.scroll_col, grid.cursor_col + 1))
            if used - col_gap <= data_w:
                break
            grid.scroll_col += 1

        vis_cols: list[tuple[int, int]] = []
        rem_w = data_w
        for col_idx in range(grid.scroll_col, len(grid.columns)):
            if rem_w <= 0:
                break
            w = min(col_widths[col_idx], rem_w)
            vis_cols.append((col_idx, w))
            rem_w -= w + col_gap

        # Row 0: Crisp btop-style column headers (e.g. "Id:   Name:   Email:   Price:")
        renderer.put_str(inner.y, inner.x, "     ", role=ColorRole.HEADER, max_width=gutter_w)
        cx = data_x
        for col_idx, w in vis_cols:
            self._last_col_spans.append((col_idx, cx, cx + w - 1))
            col_name = grid.columns[col_idx]
            if grid.sort_col == col_name:
                label = f"{col_name}{'▼' if grid.sort_desc else '▲'}"
            else:
                label = f"{col_name}:"
            is_cur_col = col_idx == grid.cursor_col and focused
            renderer.put_str(
                inner.y,
                cx,
                renderer.clip(label, w),
                role=ColorRole.HOTKEY if is_cur_col else ColorRole.HEADER,
                max_width=w,
                pad_width=w,
                bold=True,
                underline=is_cur_col,
            )
            cx += w + col_gap

        if inner.height < 2:
            return

        rows_start_y = inner.y + 1
        rows_h = inner.height - 1

        if not views:
            renderer.put_str(
                rows_start_y,
                inner.x,
                "(0 rows)",
                role=ColorRole.MUTED,
                max_width=inner.width,
            )
            return

        # Vertical scroll
        if grid.cursor_row < grid.scroll_row:
            grid.scroll_row = grid.cursor_row
        elif grid.cursor_row >= grid.scroll_row + max(1, rows_h):
            grid.scroll_row = grid.cursor_row - max(1, rows_h) + 1

        row_highlight_role = ColorRole.ROW_SELECTED if focused else ColorRole.ROW_SELECTED_DIM

        for offset in range(max(0, rows_h)):
            r_idx = grid.scroll_row + offset
            y = rows_start_y + offset
            if r_idx >= len(views):
                break
            rv = views[r_idx]
            is_cur_row = r_idx == grid.cursor_row
            is_odd = (r_idx % 2) == 1

            if rv.is_staged_insert:
                row_status: RowChangeKind | None = RowChangeKind.INSERT
            elif rv.row_key is not None:
                row_status = self._state.staging.get_row_status(rv.row_key)
            else:
                row_status = None

            if row_status == RowChangeKind.INSERT:
                marker, marker_role = "[+]", ColorRole.STAGED_INSERT
            elif row_status == RowChangeKind.UPDATE:
                marker, marker_role = "[~]", ColorRole.STAGED_UPDATE
            elif row_status == RowChangeKind.DELETE:
                marker, marker_role = "[-]", ColorRole.STAGED_DELETE
            else:
                marker, marker_role = "   ", ColorRole.MUTED

            # Fill entire row with zebra background (bicolore) or active record highlight bar
            base_row_role = (
                row_highlight_role
                if is_cur_row
                else (ColorRole.ROW_ODD if is_odd else ColorRole.ROW_EVEN)
            )
            renderer.put_str(
                y,
                inner.x,
                " " * inner.width,
                role=base_row_role,
                max_width=inner.width,
            )

            ptr = renderer.box.pointer if is_cur_row else " "
            gutter_text = f"{ptr}{marker}" if has_staged_rows else f"{ptr} "
            renderer.put_str(
                y,
                inner.x,
                gutter_text,
                role=(
                    row_highlight_role
                    if is_cur_row
                    else (marker_role if row_status is not None else base_row_role)
                ),
                max_width=gutter_w,
                bold=is_cur_row or row_status is not None,
            )

            cx = data_x
            for col_idx, w in vis_cols:
                col_name = grid.columns[col_idx]
                raw_val = rv.raw_values[col_idx] if col_idx < len(rv.raw_values) else None
                cell_modified = False
                display_val = raw_val
                if not rv.is_staged_insert and rv.row_key is not None:
                    cell_modified, override = self._state.staging.get_cell_override(
                        rv.row_key, col_name
                    )
                    if cell_modified:
                        display_val = override

                text = _format_cell(display_val)
                is_numeric = isinstance(display_val, (int, float)) and not isinstance(display_val, bool)
                clipped = renderer.clip(text, w)
                # Right-align numeric columns like btop's Pid/Threads/MemB/Cpu%
                aligned = clipped.rjust(w) if is_numeric else clipped.ljust(w)

                is_cur_cell = is_cur_row and col_idx == grid.cursor_col
                if is_cur_cell and focused:
                    role = ColorRole.SELECTED
                    bold = True
                elif is_cur_row:
                    role = row_highlight_role
                    bold = cell_modified or row_status is not None or col_idx == primary_col_idx
                elif row_status == RowChangeKind.DELETE:
                    role = ColorRole.STAGED_DELETE
                    bold = False
                elif row_status == RowChangeKind.INSERT:
                    role = ColorRole.STAGED_INSERT
                    bold = False
                elif cell_modified:
                    role = ColorRole.STAGED_UPDATE
                    bold = True
                elif display_val is None:
                    role = ColorRole.COL_NULL_ODD if is_odd else ColorRole.COL_NULL_EVEN
                    bold = False
                elif col_idx == 0 and (col_name.lower() == "id" or col_name.lower().endswith("_id") or is_numeric):
                    role = ColorRole.COL_PK_ODD if is_odd else ColorRole.COL_PK_EVEN
                    bold = True
                elif col_idx == primary_col_idx:
                    role = ColorRole.COL_PRIMARY_ODD if is_odd else ColorRole.COL_PRIMARY_EVEN
                    bold = False
                elif is_numeric:
                    role = ColorRole.COL_NUM_ODD if is_odd else ColorRole.COL_NUM_EVEN
                    bold = False
                else:
                    role = ColorRole.ROW_ODD if is_odd else ColorRole.ROW_EVEN
                    bold = False

                renderer.put_str(
                    y,
                    cx,
                    aligned,
                    role=role,
                    max_width=w,
                    bold=bold,
                    underline=is_cur_row and cell_modified,
                )
                cx += w + col_gap


def _format_cell(value: Any) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, float):
        return f"{value:.2f}" if abs(value) < 1_000_000 else f"{value:g}"
    if isinstance(value, (bytes, bytearray, memoryview)):
        raw = bytes(value)
        if len(raw) <= 8:
            return f"0x{raw.hex()}"
        return f"<BLOB {len(raw)}B>"
    return str(value)
