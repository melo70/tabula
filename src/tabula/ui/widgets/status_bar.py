"""Top metrics bar and bottom contextual keybinding/status bar widgets."""

from __future__ import annotations

from pathlib import Path

from tabula import __version__
from tabula.core.state import StateStore
from tabula.ui.keymap import KeyMap
from tabula.ui.renderer import Rect, SafeRenderer
from tabula.ui.theme import ColorRole
from tabula.ui.widgets.base import Widget


class TopStatusBarWidget(Widget):
    """Dense btop-style header bar displaying DB path, mode, staging status, and metrics."""

    def __init__(self, state: StateStore) -> None:
        self._state = state

    def render(self, renderer: SafeRenderer, rect: Rect, *, focused: bool = False) -> None:
        if rect.is_empty:
            return
        renderer.fill_rect(rect, char=" ", role=ColorRole.STATUS_BAR)

        db_label = self._state.db_path
        if db_label != ":memory:" and len(db_label) > 32:
            db_label = f"…/{Path(db_label).name}"

        mode_badge = "RO" if self._state.read_only else "RW"
        ins, upd, dels = self._state.staging.counts_by_kind()
        total_staged = ins + upd + dels
        if total_staged == 0:
            tx_badge = "CLEAN"
            tx_role = ColorRole.STATUS_CLEAN
        else:
            tx_badge = f"STAGED:{total_staged} (+{ins} ~{upd} -{dels})"
            tx_role = ColorRole.STATUS_STAGED

        metrics = self._state.db_metrics
        tables_count = len(self._state.schema_tree.tables)
        views_count = len(self._state.schema_tree.views)
        right_text = (
            f"Theme:{renderer.theme.display_name} │ SQLite {metrics.sqlite_version} │ "
            f"{metrics.journal_mode} │ {metrics.size_human} │ T:{tables_count} V:{views_count} "
        )

        x = rect.x
        brand = f" TABULA v{__version__} "
        renderer.put_str(rect.y, x, brand, role=ColorRole.STATUS_BAR, bold=True)
        x += len(brand)

        sep = "│ "
        renderer.put_str(rect.y, x, sep, role=ColorRole.STATUS_BAR)
        x += len(sep)

        db_seg = f"{db_label} "
        renderer.put_str(rect.y, x, db_seg, role=ColorRole.STATUS_BAR)
        x += len(db_seg)

        mode_seg = f"[{mode_badge}] "
        renderer.put_str(
            rect.y,
            x,
            mode_seg,
            role=ColorRole.STATUS_RO if self._state.read_only else ColorRole.STATUS_BAR,
            bold=True,
        )
        x += len(mode_seg)

        tx_seg = f"[{tx_badge}] "
        renderer.put_str(rect.y, x, tx_seg, role=tx_role, bold=True)
        x += len(tx_seg)

        avail_right = rect.right - x - 1
        if avail_right >= 12:
            clipped_right = renderer.clip(right_text, avail_right)
            rx = rect.right - len(clipped_right) - 1
            renderer.put_str(rect.y, rx, clipped_right, role=ColorRole.STATUS_BAR)


class BottomStatusBarWidget(Widget):
    """Footer bar displaying contextual keyhints and transient status notifications."""

    def __init__(self, state: StateStore) -> None:
        self._state = state

    def render(self, renderer: SafeRenderer, rect: Rect, *, focused: bool = False) -> None:
        if rect.is_empty:
            return
        renderer.fill_rect(rect, char=" ", role=ColorRole.STATUS_BAR)

        hints = KeyMap.hints_for(
            self._state.active_panel,
            sql_insert_mode=self._state.sql_insert_mode,
        )
        hint_parts = [f"[{k}]{lbl}" for k, lbl in hints]
        hints_text = " " + " ".join(hint_parts)

        msg = self._state.status_message
        level = self._state.status_level
        msg_role = {
            "error": ColorRole.ERROR,
            "warn": ColorRole.WARNING,
            "success": ColorRole.SUCCESS,
        }.get(level, ColorRole.STATUS_BAR)

        if msg and level in ("error", "warn"):
            full = f" {level.upper()}: {msg}"
            renderer.put_str(
                rect.y,
                rect.x,
                renderer.clip(full, rect.width - 1),
                role=msg_role,
                max_width=rect.width - 1,
                bold=True,
            )
            return

        # Show hints on the left and status message on the right if room allows
        max_hints = rect.width - 1
        if msg and rect.width > 50:
            msg_budget = min(len(msg) + 3, rect.width // 3)
            max_hints = max(10, rect.width - msg_budget - 2)
            clipped_msg = renderer.clip(f" {msg} ", msg_budget)
            mx = max(rect.x + max_hints, rect.right - len(clipped_msg) - 1)
            renderer.put_str(rect.y, mx, clipped_msg, role=msg_role, max_width=msg_budget)

        renderer.put_str(
            rect.y,
            rect.x,
            renderer.clip(hints_text, max_hints),
            role=ColorRole.STATUS_BAR,
            max_width=max_hints,
        )
