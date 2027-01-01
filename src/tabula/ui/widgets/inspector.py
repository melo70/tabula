"""btop-styled Structure, Indexes, Foreign Keys, Triggers, and DDL Inspector card."""

from __future__ import annotations

from collections.abc import Sequence

from tabula.core.state import InspectorTab, PanelId, StateStore
from tabula.ui.renderer import BorderPill, Rect, SafeRenderer
from tabula.ui.theme import ColorRole
from tabula.ui.widgets.base import Panel


class InspectorWidget(Panel):
    """Top-right btop card inspecting SQLite PRAGMA metadata and DDL with bicolore rows."""

    def __init__(self, state: StateStore) -> None:
        super().__init__(PanelId.INSPECTOR, state)
        self._last_line_count: int = 0
        self._last_subtab_y: int = -1
        self._last_subtab_spans: list[tuple[InspectorTab, int, int]] = []

    @property
    def title(self) -> str:
        return "[2] SQL │ [4] Inspector"

    def top_left_pills(self) -> Sequence[BorderPill]:
        return (
            BorderPill(hotkey="2", label=" sql", active=False),
            BorderPill(hotkey="4", label=" inspector", active=True),
        )

    def top_right_pills(self) -> Sequence[BorderPill]:
        if self._state.selected_object is None:
            return (BorderPill(hotkey="", label="no selection", active=False),)
        obj = self._state.selected_object
        return (BorderPill(hotkey="", label=f"{obj.obj_type}:{obj.name}", active=True),)

    def bottom_left_pills(self) -> Sequence[BorderPill]:
        return (
            BorderPill(hotkey="←→", label=" subtab", active=True),
            BorderPill(hotkey="↑↓", label=" scroll", active=True),
            BorderPill(hotkey="I", label=" integrity", active=True),
        )

    def bottom_right_pills(self) -> Sequence[BorderPill]:
        total = max(1, self._last_line_count)
        pos = min(self._state.inspector_scroll + 1, total)
        return (BorderPill(hotkey="", label=f"{pos}/{total}", active=False),)

    def scrollbar_metrics(self, inner_height: int) -> tuple[int, int, int] | None:
        body_h = max(0, inner_height - 1)
        if body_h <= 0 or self._last_line_count <= body_h:
            return None
        return (self._state.inspector_scroll, body_h, self._last_line_count)

    def scroll(self, delta: int) -> None:
        self._state.inspector_scroll = max(0, self._state.inspector_scroll + delta)

    def _render_content(
        self,
        renderer: SafeRenderer,
        inner: Rect,
        *,
        focused: bool,
    ) -> None:
        if inner.height < 2:
            return

        # Row 0: sub-tab strip
        self._render_subtabs(renderer, inner.y, inner.x, inner.width)

        body = Rect(
            y=inner.y + 1,
            x=inner.x,
            height=max(0, inner.height - 1),
            width=inner.width,
        )
        if body.is_empty:
            return

        obj = self._state.selected_object
        details = self._state.selected_table_details
        if obj is None:
            self._last_line_count = 0
            renderer.put_str(
                body.y,
                body.x,
                "Select a table, view, index, or trigger in ¹schema.",
                role=ColorRole.MUTED,
                max_width=body.width,
            )
            return

        # Each line: (text, explicit_role_or_None_for_bicolore)
        lines: list[tuple[str, ColorRole | None]] = []
        tab = self._state.inspector_tab

        if obj.obj_type in ("index", "trigger") and tab != InspectorTab.DDL:
            lines.append((f"{obj.obj_type.upper()}: {obj.name} (on {obj.table_name})", ColorRole.HEADER))
            for raw in (obj.ddl or "(auto-generated / no DDL)").splitlines():
                lines.append((raw, None))
        elif details is None:
            for raw in (obj.ddl or "(no DDL available)").splitlines():
                lines.append((raw, None))
        elif tab == InspectorTab.COLUMNS:
            hdr = f"{'PK':<4} {'Name':<20} {'Type':<14} {'Null':<6} {'Default'}"
            lines.append((hdr, ColorRole.HEADER))
            for col in details.columns:
                pk_s = f"PK{col.pk_index}" if col.is_pk else ""
                nn_s = "NO" if col.notnull else "YES"
                dflt = "" if col.default_value is None else col.default_value
                row_s = f"{pk_s:<4} {col.name:<20} {col.col_type:<14} {nn_s:<6} {dflt}"
                lines.append((row_s, None))
            meta = (
                f"Rows: {details.row_count if details.row_count is not None else '?'}  │  "
                f"RowID: {'YES' if details.has_rowid else 'WITHOUT ROWID'}  │  "
                f"Editable: {'YES' if details.is_editable else 'NO'}"
            )
            lines.append(("", ColorRole.DEFAULT))
            lines.append((meta, ColorRole.MUTED))

        elif tab == InspectorTab.INDEXES:
            if not details.indexes:
                lines.append(("(no indexes)", ColorRole.MUTED))
            else:
                hdr = f"{'Name':<26} {'Uniq':<5} {'Orig':<5} {'Columns'}"
                lines.append((hdr, ColorRole.HEADER))
                for idx in details.indexes:
                    cols = ", ".join(idx.columns)
                    uniq = "YES" if idx.unique else "NO"
                    lines.append((f"{idx.name:<26} {uniq:<5} {idx.origin:<5} {cols}", None))

        elif tab == InspectorTab.FOREIGN_KEYS:
            if not details.foreign_keys:
                lines.append(("(no foreign keys)", ColorRole.MUTED))
            else:
                hdr = f"{'Column':<18} {'Ref Table':<18} {'Ref Col':<14} {'On Del':<10} {'On Upd'}"
                lines.append((hdr, ColorRole.HEADER))
                for fk in details.foreign_keys:
                    lines.append(
                        (
                            f"{fk.from_col:<18} {fk.ref_table:<18} {fk.to_col:<14} "
                            f"{fk.on_delete:<10} {fk.on_update}",
                            None,
                        )
                    )

        elif tab == InspectorTab.TRIGGERS:
            if not details.triggers:
                lines.append(("(no triggers)", ColorRole.MUTED))
            else:
                for trig in details.triggers:
                    lines.append((f"-- Trigger: {trig.name}", ColorRole.COL_PRIMARY_EVEN))
                    for dl in trig.ddl.splitlines():
                        lines.append((dl, None))
                    lines.append(("", ColorRole.DEFAULT))

        elif tab == InspectorTab.DDL:
            ddl_text = details.ddl or obj.ddl or "(no DDL available)"
            for dl in ddl_text.splitlines():
                role = ColorRole.SQL_KEYWORD if dl.strip().upper().startswith("CREATE") else None
                lines.append((dl, role))

        self._last_line_count = len(lines)
        max_scroll = max(0, len(lines) - body.height)
        self._state.inspector_scroll = min(self._state.inspector_scroll, max_scroll)
        start = self._state.inspector_scroll

        for offset in range(body.height):
            idx = start + offset
            if idx >= len(lines):
                break
            text, explicit_role = lines[idx]
            is_odd = (idx % 2) == 1
            role = (
                explicit_role
                if explicit_role is not None
                else (ColorRole.ROW_ODD if is_odd else ColorRole.ROW_EVEN)
            )
            renderer.put_str(
                body.y + offset,
                body.x,
                renderer.clip(text, body.width),
                role=role,
                max_width=body.width,
                pad_width=body.width if explicit_role is None else None,
            )

    def hit_test_subtab(self, y: int, x: int) -> InspectorTab | None:
        """Return the clicked ``InspectorTab`` if ``(y, x)`` hits the subtab bar."""
        if y != self._last_subtab_y:
            return None
        for tab, x1, x2 in self._last_subtab_spans:
            if x1 <= x <= x2:
                return tab
        return None

    def _render_subtabs(self, renderer: SafeRenderer, y: int, x: int, width: int) -> None:
        self._last_subtab_y = y
        self._last_subtab_spans = []
        cur_x = x
        for tab in InspectorTab:
            is_active = tab == self._state.inspector_tab
            label = f" {tab.value} "
            if cur_x + len(label) > x + width:
                break
            renderer.put_str(
                y,
                cur_x,
                label,
                role=ColorRole.ROW_SELECTED if is_active else ColorRole.MUTED,
                max_width=x + width - cur_x,
                bold=is_active,
            )
            self._last_subtab_spans.append((tab, cur_x, cur_x + len(label) - 1))
            cur_x += len(label) + 1
