"""btop-styled collapsible SQLite schema tree with bicolore rows and border pills."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from tabula.core.events import Event, EventKind
from tabula.core.state import PanelId, StateStore
from tabula.db.introspection import SchemaObject
from tabula.ui.renderer import BorderPill, Rect, SafeRenderer
from tabula.ui.theme import ColorRole
from tabula.ui.widgets.base import Panel


@dataclass(frozen=True)
class TreeRow:
    """Flattened visible row in the schema browser."""

    is_category: bool
    category_key: str
    label: str
    obj: SchemaObject | None = None
    count: int | None = None


class SchemaTreeWidget(Panel):
    """Left-hand independent btop card listing SQLite schema objects."""

    def __init__(self, state: StateStore) -> None:
        super().__init__(PanelId.SCHEMA, state)
        self._expanded: dict[str, bool] = {
            "tables": True,
            "views": True,
            "indexes": False,
            "triggers": False,
        }
        self._cursor: int = 0
        self._scroll: int = 0
        self._rows: list[TreeRow] = []
        self._last_inner: Rect | None = None
        self.rebuild()

    @property
    def title(self) -> str:
        return "[1] Schema"

    def top_left_pills(self) -> Sequence[BorderPill]:
        return (BorderPill(hotkey="1", label=" schema", active=True),)

    def top_right_pills(self) -> Sequence[BorderPill]:
        total = self._state.schema_tree.total_objects
        suffix = "+int" if self._state.show_internal_tables else ""
        return (BorderPill(hotkey="", label=f"{total}{suffix}", active=False),)

    def bottom_left_pills(self) -> Sequence[BorderPill]:
        return (
            BorderPill(hotkey="↵", label=" open", active=True),
            BorderPill(hotkey="i", label=" int", active=self._state.show_internal_tables),
            BorderPill(hotkey="r", label=" sync", active=True),
        )

    def bottom_right_pills(self) -> Sequence[BorderPill]:
        if not self._rows:
            return (BorderPill(hotkey="", label="0/0", active=False),)
        return (BorderPill(hotkey="", label=f"{self._cursor + 1}/{len(self._rows)}", active=True),)

    def scrollbar_metrics(self, inner_height: int) -> tuple[int, int, int] | None:
        if not self._rows or inner_height <= 0:
            return None
        return (self._scroll, inner_height, len(self._rows))

    def on_event(self, event: Event) -> None:
        if event.kind == EventKind.SCHEMA_CHANGED:
            self.rebuild()

    def rebuild(self) -> None:
        """Recompute flattened visible rows from the current SchemaTree."""
        tree = self._state.schema_tree
        sections: list[tuple[str, str, tuple[SchemaObject, ...]]] = [
            ("tables", "Tables", tree.tables),
            ("views", "Views", tree.views),
            ("indexes", "Indexes", tree.indexes),
            ("triggers", "Triggers", tree.triggers),
        ]
        rows: list[TreeRow] = []
        for key, title, items in sections:
            is_open = self._expanded.get(key, True)
            marker = "▼" if is_open else "▶"
            rows.append(
                TreeRow(
                    is_category=True,
                    category_key=key,
                    label=f"{marker} {title} ({len(items)})",
                    count=len(items),
                )
            )
            if is_open:
                for obj in items:
                    rows.append(
                        TreeRow(
                            is_category=False,
                            category_key=key,
                            label=obj.name,
                            obj=obj,
                            count=obj.row_count,
                        )
                    )
        self._rows = rows
        if not self._rows:
            self._cursor = 0
        else:
            self._cursor = max(0, min(self._cursor, len(self._rows) - 1))

    @property
    def current_row(self) -> TreeRow | None:
        if 0 <= self._cursor < len(self._rows):
            return self._rows[self._cursor]
        return None

    def move_cursor(self, delta: int) -> None:
        if not self._rows:
            return
        self._cursor = max(0, min(self._cursor + delta, len(self._rows) - 1))

    def jump_home(self) -> None:
        self._cursor = 0

    def jump_end(self) -> None:
        if self._rows:
            self._cursor = len(self._rows) - 1

    def toggle_current_category(self) -> bool:
        row = self.current_row
        if row is None:
            return False
        if row.is_category:
            self._expanded[row.category_key] = not self._expanded.get(row.category_key, True)
            self.rebuild()
            return True
        return False

    def collapse_current(self) -> None:
        row = self.current_row
        if row is None:
            return
        self._expanded[row.category_key] = False
        self.rebuild()
        for idx, item in enumerate(self._rows):
            if item.is_category and item.category_key == row.category_key:
                self._cursor = idx
                break

    def expand_current(self) -> None:
        row = self.current_row
        if row is None:
            return
        if row.is_category and not self._expanded.get(row.category_key, True):
            self._expanded[row.category_key] = True
            self.rebuild()

    def hit_test_row(self, y: int, x: int) -> int | None:
        """Return the ``TreeRow`` index clicked at screen coordinates ``(y, x)``, or None."""
        inner = self._last_inner
        if inner is None or not (inner.y <= y < inner.bottom and inner.x <= x < inner.right):
            return None
        idx = self._scroll + (y - inner.y)
        if 0 <= idx < len(self._rows):
            return idx
        return None

    def set_cursor(self, idx: int) -> None:
        if self._rows:
            self._cursor = max(0, min(idx, len(self._rows) - 1))

    def _render_content(
        self,
        renderer: SafeRenderer,
        inner: Rect,
        *,
        focused: bool,
    ) -> None:
        self._last_inner = inner
        if not self._rows:
            renderer.put_str(
                inner.y,
                inner.x,
                "(empty database)",
                role=ColorRole.MUTED,
                max_width=inner.width,
            )
            return

        if self._cursor < self._scroll:
            self._scroll = self._cursor
        elif self._cursor >= self._scroll + inner.height:
            self._scroll = self._cursor - inner.height + 1

        selected_name = (
            self._state.selected_object.name if self._state.selected_object is not None else None
        )
        selected_type = (
            self._state.selected_object.obj_type
            if self._state.selected_object is not None
            else None
        )

        for offset in range(inner.height):
            idx = self._scroll + offset
            y = inner.y + offset
            if idx >= len(self._rows):
                break
            row = self._rows[idx]
            is_cursor = idx == self._cursor
            is_odd = (idx % 2) == 1

            if row.is_category:
                text = renderer.clip(row.label, inner.width)
                role = (
                    ColorRole.ROW_SELECTED
                    if (is_cursor and focused)
                    else (ColorRole.ROW_SELECTED_DIM if is_cursor else ColorRole.HEADER)
                )
                renderer.put_str(
                    y,
                    inner.x,
                    text,
                    role=role,
                    max_width=inner.width,
                    pad_width=inner.width,
                    bold=True,
                )
            else:
                assert row.obj is not None
                is_active_obj = (
                    row.obj.name == selected_name and row.obj.obj_type == selected_type
                )
                base_role = (
                    ColorRole.ROW_SELECTED
                    if (is_cursor and focused)
                    else (
                        ColorRole.ROW_SELECTED_DIM
                        if is_cursor
                        else (ColorRole.ROW_ODD if is_odd else ColorRole.ROW_EVEN)
                    )
                )
                renderer.put_str(y, inner.x, " " * inner.width, role=base_role, max_width=inner.width)

                prefix = f" {renderer.box.pointer} " if is_active_obj else "   "
                count_str = f" {row.count}" if row.count is not None else ""
                avail_name = max(1, inner.width - len(prefix) - len(count_str))
                clipped_name = renderer.clip(row.label, avail_name)

                if is_cursor:
                    name_role = base_role
                    cnt_role = base_role
                elif row.obj.obj_type == "table":
                    name_role = ColorRole.COL_PRIMARY_ODD if is_odd else ColorRole.COL_PRIMARY_EVEN
                    cnt_role = ColorRole.COL_NUM_ODD if is_odd else ColorRole.COL_NUM_EVEN
                elif row.obj.obj_type == "view":
                    name_role = ColorRole.COL_NUM_ODD if is_odd else ColorRole.COL_NUM_EVEN
                    cnt_role = ColorRole.COL_NULL_ODD if is_odd else ColorRole.COL_NULL_EVEN
                else:
                    name_role = base_role
                    cnt_role = base_role

                renderer.put_str(
                    y,
                    inner.x,
                    prefix,
                    role=ColorRole.HOTKEY if (is_active_obj and not is_cursor) else name_role,
                    max_width=len(prefix),
                    bold=is_active_obj or is_cursor,
                )
                renderer.put_str(
                    y,
                    inner.x + len(prefix),
                    clipped_name,
                    role=name_role,
                    max_width=avail_name,
                    bold=is_active_obj or is_cursor,
                )
                if count_str:
                    cx = inner.right - len(count_str)
                    if cx > inner.x + len(prefix):
                        renderer.put_str(
                            y,
                            cx,
                            count_str,
                            role=cnt_role,
                            max_width=len(count_str),
                        )
