"""Collapsible SQLite schema tree widget (Tables, Views, Indexes, Triggers)."""

from __future__ import annotations

from dataclasses import dataclass

from tabula.core.events import Event, EventKind
from tabula.core.state import PanelId, StateStore
from tabula.db.introspection import SchemaObject
from tabula.ui.renderer import Rect, SafeRenderer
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
    """Left-hand collapsible tree listing SQLite schema objects."""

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
        self.rebuild()

    @property
    def title(self) -> str:
        return "[1] Schema"

    def right_badge(self) -> str:
        total = self._state.schema_tree.total_objects
        suffix = "+int" if self._state.show_internal_tables else ""
        return f"{total}{suffix}"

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
        """Toggle expand/collapse on the highlighted category (or its parent). Returns True if toggled."""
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
        # Move cursor to the category header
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

    def _render_content(
        self,
        renderer: SafeRenderer,
        inner: Rect,
        *,
        focused: bool,
    ) -> None:
        if not self._rows:
            renderer.put_str(
                inner.y,
                inner.x,
                "(empty database)",
                role=ColorRole.MUTED,
                max_width=inner.width,
            )
            return

        # Keep cursor inside visible window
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

            if row.is_category:
                text = renderer.clip(row.label, inner.width)
                role = ColorRole.SELECTED if (is_cursor and focused) else ColorRole.HEADER
                renderer.put_str(
                    y,
                    inner.x,
                    text,
                    role=role,
                    max_width=inner.width,
                    pad_width=inner.width if is_cursor else None,
                    reverse=is_cursor and not focused,
                )
            else:
                assert row.obj is not None
                is_active_obj = (
                    row.obj.name == selected_name and row.obj.obj_type == selected_type
                )
                prefix = " • " if is_active_obj else "   "
                count_str = f" [{row.count}]" if row.count is not None else ""
                avail_name = max(1, inner.width - len(prefix) - len(count_str))
                clipped_name = renderer.clip(row.label, avail_name)
                line = f"{prefix}{clipped_name}{count_str}"
                if is_cursor and focused:
                    role = ColorRole.SELECTED
                elif is_active_obj:
                    role = ColorRole.TITLE_ACTIVE
                else:
                    role = ColorRole.DEFAULT
                renderer.put_str(
                    y,
                    inner.x,
                    line,
                    role=role,
                    max_width=inner.width,
                    pad_width=inner.width if is_cursor else None,
                    reverse=is_cursor and not focused,
                )
