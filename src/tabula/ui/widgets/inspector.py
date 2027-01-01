"""Structure, Indexes, Foreign Keys, Triggers, and DDL Inspector widget."""

from __future__ import annotations

from tabula.core.state import InspectorTab, PanelId, StateStore
from tabula.ui.renderer import Rect, SafeRenderer
from tabula.ui.theme import ColorRole
from tabula.ui.widgets.base import Panel


class InspectorWidget(Panel):
    """Top-right tab inspecting SQLite PRAGMA metadata and DDL."""

    def __init__(self, state: StateStore) -> None:
        super().__init__(PanelId.INSPECTOR, state)

    @property
    def title(self) -> str:
        return "[2] SQL │ [4] Inspector"

    def right_badge(self) -> str:
        if self._state.selected_object is None:
            return "No Selection"
        obj = self._state.selected_object
        return f"{obj.obj_type}:{obj.name}"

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
            renderer.put_str(
                body.y,
                body.x,
                "Select a table, view, index, or trigger in [1] Schema.",
                role=ColorRole.MUTED,
                max_width=body.width,
            )
            return

        lines: list[tuple[str, ColorRole]] = []
        tab = self._state.inspector_tab

        if obj.obj_type in ("index", "trigger") and tab != InspectorTab.DDL:
            lines.append((f"{obj.obj_type.upper()}: {obj.name} (on {obj.table_name})", ColorRole.HEADER))
            lines.append(("Switch to DDL tab or view raw definition below:", ColorRole.MUTED))
            for raw in (obj.ddl or "(auto-generated / no DDL)").splitlines():
                lines.append((raw, ColorRole.DEFAULT))
        elif details is None:
            for raw in (obj.ddl or "(no DDL available)").splitlines():
                lines.append((raw, ColorRole.DEFAULT))
        elif tab == InspectorTab.COLUMNS:
            hdr = f"{'PK':<4} {'Name':<20} {'Type':<14} {'Null':<6} {'Default'}"
            lines.append((hdr, ColorRole.HEADER))
            for col in details.columns:
                pk_s = f"PK{col.pk_index}" if col.is_pk else ""
                nn_s = "NO" if col.notnull else "YES"
                dflt = "" if col.default_value is None else col.default_value
                row_s = f"{pk_s:<4} {col.name:<20} {col.col_type:<14} {nn_s:<6} {dflt}"
                lines.append((row_s, ColorRole.DEFAULT))
            meta = (
                f"Rows: {details.row_count if details.row_count is not None else '?'}  |  "
                f"RowID: {'YES' if details.has_rowid else 'WITHOUT ROWID'}  |  "
                f"Editable: {'YES' if details.is_editable else 'NO'}"
            )
            lines.append(("", ColorRole.DEFAULT))
            lines.append((meta, ColorRole.MUTED))

        elif tab == InspectorTab.INDEXES:
            if not details.indexes:
                lines.append(("(no indexes)", ColorRole.MUTED))
            else:
                hdr = f"{'Name':<24} {'Uniq':<5} {'Orig':<5} {'Columns'}"
                lines.append((hdr, ColorRole.HEADER))
                for idx in details.indexes:
                    cols = ", ".join(idx.columns)
                    uniq = "YES" if idx.unique else "NO"
                    lines.append(
                        (f"{idx.name:<24} {uniq:<5} {idx.origin:<5} {cols}", ColorRole.DEFAULT)
                    )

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
                            ColorRole.DEFAULT,
                        )
                    )

        elif tab == InspectorTab.TRIGGERS:
            if not details.triggers:
                lines.append(("(no triggers)", ColorRole.MUTED))
            else:
                for trig in details.triggers:
                    lines.append((f"-- Trigger: {trig.name}", ColorRole.HEADER))
                    for dl in trig.ddl.splitlines():
                        lines.append((dl, ColorRole.DEFAULT))
                    lines.append(("", ColorRole.DEFAULT))

        elif tab == InspectorTab.DDL:
            ddl_text = details.ddl or obj.ddl or "(no DDL available)"
            for dl in ddl_text.splitlines():
                lines.append((dl, ColorRole.SQL_KEYWORD if dl.strip().upper().startswith("CREATE") else ColorRole.DEFAULT))

        max_scroll = max(0, len(lines) - body.height)
        self._state.inspector_scroll = min(self._state.inspector_scroll, max_scroll)
        start = self._state.inspector_scroll

        for offset in range(body.height):
            idx = start + offset
            if idx >= len(lines):
                break
            text, role = lines[idx]
            renderer.put_str(
                body.y + offset,
                body.x,
                renderer.clip(text, body.width),
                role=role,
                max_width=body.width,
            )

    def _render_subtabs(self, renderer: SafeRenderer, y: int, x: int, width: int) -> None:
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
                role=ColorRole.SELECTED if is_active else ColorRole.MUTED,
                max_width=x + width - cur_x,
            )
            cur_x += len(label) + 1
