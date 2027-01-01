"""Data Grid widget with full current-record highlight, closed dividers, and staging badges."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from tabula.core.state import PanelId, StateStore
from tabula.core.transactions import RowChangeKind, RowKey, StagedInsert
from tabula.ui.renderer import Rect, SafeRenderer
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
    """Bottom-right navigable Data Grid highlighting the current record and staged edits."""

    def __init__(self, state: StateStore) -> None:
        super().__init__(PanelId.GRID, state)

    @property
    def title(self) -> str:
        tbl = self._state.grid.source_table
        if tbl:
            return f"[3] Grid: {tbl}"
        if self._state.grid.columns:
            return "[3] Query Result"
        return "[3] Grid"

    def right_badge(self) -> str:
        grid = self._state.grid
        parts: list[str] = []
        if grid.filter_where:
            parts.append("FILTER")
        if grid.sort_col:
            arrow = "▼" if grid.sort_desc else "▲"
            parts.append(f"{grid.sort_col}{arrow}")
        views_count = len(self.build_visible_rows())
        if views_count > 0:
            parts.append(f"Row {grid.cursor_row + 1}/{views_count}")
        parts.append(f"P{grid.page + 1}/{grid.total_pages}")
        parts.append(f"{grid.total_rows}r")
        if grid.last_elapsed_ms > 0:
            parts.append(f"{grid.last_elapsed_ms:.1f}ms")
        return " │ ".join(parts)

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

    def current_record_lines(self) -> list[str]:
        """Format all columns and effective values of the current record for Record Viewer."""
        rv = self.current_row_view()
        cols = self._state.grid.columns
        if rv is None or not cols:
            return []
        max_col = min(28, max(len(c) for c in cols))
        lines: list[str] = []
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
            lines.append(f"{col:<{max_col}} : {_format_cell(val)}{tag}")
        return lines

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

    def _render_content(
        self,
        renderer: SafeRenderer,
        inner: Rect,
        *,
        focused: bool,
    ) -> None:
        grid = self._state.grid
        if not grid.columns:
            msg = "No data loaded. Select a table in [1] Schema or run a query in [2] SQL."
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

        # 5-char gutter: "▸[+] " / " [~] " / "▸    "
        gutter_w = 5
        data_x = inner.x + gutter_w
        data_w = max(1, inner.width - gutter_w)

        # Horizontal scroll so active column stays visible
        if grid.cursor_col < grid.scroll_col:
            grid.scroll_col = grid.cursor_col
        while grid.scroll_col < grid.cursor_col:
            used = sum(col_widths[c] + 1 for c in range(grid.scroll_col, grid.cursor_col + 1))
            if used <= data_w:
                break
            grid.scroll_col += 1

        vis_cols: list[tuple[int, int]] = []  # (col_idx, width)
        sep_xs: list[int] = [inner.x + gutter_w - 1]
        rem_w = data_w
        scan_x = data_x
        for col_idx in range(grid.scroll_col, len(grid.columns)):
            if rem_w <= 0:
                break
            w = min(col_widths[col_idx], rem_w)
            vis_cols.append((col_idx, w))
            scan_x += w
            if scan_x < inner.right:
                sep_xs.append(scan_x)
                scan_x += 1
            rem_w -= w + 1

        frame_role = ColorRole.BORDER_ACTIVE if focused else ColorRole.BORDER

        # Row 0: Column header
        renderer.put_str(inner.y, inner.x, " ST ", role=ColorRole.HEADER, max_width=gutter_w - 1)
        renderer.put_str(
            inner.y,
            inner.x + gutter_w - 1,
            renderer.box.v,
            role=frame_role,
            max_width=1,
        )
        cx = data_x
        for col_idx, w in vis_cols:
            col_name = grid.columns[col_idx]
            if grid.sort_col == col_name:
                label = f"{col_name}{'▼' if grid.sort_desc else '▲'}"
            else:
                label = col_name
            is_cur_col = col_idx == grid.cursor_col and focused
            renderer.put_str(
                inner.y,
                cx,
                renderer.clip(label, w),
                role=ColorRole.TITLE_ACTIVE if is_cur_col else ColorRole.HEADER,
                max_width=w,
                pad_width=w,
                bold=is_cur_col,
            )
            cx += w
            if cx < inner.right:
                renderer.put_str(inner.y, cx, renderer.box.v, role=frame_role, max_width=1)
                cx += 1

        if inner.height < 2:
            return

        # Row 1: Closed horizontal divider joining panel borders (├────┼────┤)
        if inner.height >= 3:
            renderer.draw_closed_h_divider(
                inner.y + 1,
                inner.x - 1,
                inner.width + 2,
                role=frame_role,
                cross_xs=sep_xs,
            )
            rows_start_y = inner.y + 2
            rows_h = inner.height - 2
        else:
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

            # Pre-fill entire current record line for a continuous highlight band
            if is_cur_row:
                renderer.put_str(
                    y,
                    inner.x,
                    " " * inner.width,
                    role=row_highlight_role,
                    max_width=inner.width,
                )

            ptr = renderer.box.pointer if is_cur_row else " "
            gutter_text = f"{ptr}{marker}"
            renderer.put_str(
                y,
                inner.x,
                gutter_text,
                role=(
                    marker_role
                    if row_status is not None and not is_cur_row
                    else (row_highlight_role if is_cur_row else marker_role)
                ),
                max_width=gutter_w - 1,
                bold=is_cur_row,
            )
            renderer.put_str(
                y,
                inner.x + gutter_w - 1,
                renderer.box.v,
                role=row_highlight_role if is_cur_row else frame_role,
                max_width=1,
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
                is_cur_cell = is_cur_row and col_idx == grid.cursor_col

                if is_cur_cell and focused:
                    role = ColorRole.SELECTED
                    bold = True
                elif is_cur_row:
                    # Highlight the entire current record; keep subtle staging/bold emphasis
                    role = row_highlight_role
                    bold = cell_modified or row_status is not None or is_cur_cell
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
                    role = ColorRole.MUTED
                    bold = False
                else:
                    role = ColorRole.DEFAULT
                    bold = False

                renderer.put_str(
                    y,
                    cx,
                    renderer.clip(text, w),
                    role=role,
                    max_width=w,
                    pad_width=w,
                    bold=bold,
                    underline=is_cur_row and cell_modified,
                )
                cx += w
                if cx < inner.right:
                    renderer.put_str(
                        y,
                        cx,
                        renderer.box.v,
                        role=row_highlight_role if is_cur_row else frame_role,
                        max_width=1,
                    )
                    cx += 1


def _format_cell(value: Any) -> str:
    if value is None:
        return "NULL"
    if isinstance(value, (bytes, bytearray, memoryview)):
        raw = bytes(value)
        if len(raw) <= 8:
            return f"0x{raw.hex()}"
        return f"<BLOB {len(raw)}B>"
    return str(value)
