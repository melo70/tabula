"""Sleek dark btop-style top status strip and bottom notification bar."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from tabula import __version__
from tabula.core.state import StateStore
from tabula.ui.keymap import KeyMap
from tabula.ui.renderer import Rect, SafeRenderer
from tabula.ui.theme import ColorRole
from tabula.ui.widgets.base import Widget


class TopStatusBarWidget(Widget):
    """Sleek dark btop header strip displaying DB, mode, staging status, clock, and theme."""

    def __init__(self, state: StateStore) -> None:
        self._state = state
        self._theme_span: tuple[int, int, int] | None = None
        self.vim_mode_getter: object | None = None

    def hit_test_theme(self, y: int, x: int) -> bool:
        if self._theme_span is None:
            return False
        ty, x1, x2 = self._theme_span
        return y == ty and x1 <= x <= x2

    def render(self, renderer: SafeRenderer, rect: Rect, *, focused: bool = False) -> None:
        if rect.is_empty:
            return
        renderer.fill_rect(rect, char=" ", role=ColorRole.STATUS_BAR)

        db_label = self._state.db_path
        if db_label != ":memory:" and len(db_label) > 30:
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
        clock = datetime.now().strftime("%H:%M:%S")

        # Left side: TABULA • db • [RW/RO] • [CLEAN/STAGED]
        x = rect.x + 1
        renderer.put_str(rect.y, x, "TABULA", role=ColorRole.HOTKEY, bold=True)
        x += 6
        ver = f" v{__version__} "
        renderer.put_str(rect.y, x, ver, role=ColorRole.TITLE, bold=True)
        x += len(ver)

        renderer.put_str(rect.y, x, "│ ", role=ColorRole.MUTED)
        x += 2

        renderer.put_str(rect.y, x, db_label, role=ColorRole.TITLE, bold=True)
        x += len(db_label) + 1

        mode_seg = f"[{mode_badge}] "
        renderer.put_str(
            rect.y,
            x,
            mode_seg,
            role=ColorRole.STATUS_RO if self._state.read_only else ColorRole.COL_NUM_EVEN,
            bold=True,
        )
        x += len(mode_seg)

        tx_seg = f"[{tx_badge}]"
        renderer.put_str(rect.y, x, tx_seg, role=tx_role, bold=True)
        x += len(tx_seg) + 1

        # Center clock (classic btop centerpiece!)
        center_x = max(x + 2, (rect.width - len(clock)) // 2)
        if center_x + len(clock) < rect.right - 22:
            renderer.put_str(rect.y, center_x, clock, role=ColorRole.TITLE, bold=True)

        # Right side: theme + SQLite metrics
        theme_prefix = f"T:{renderer.theme.display_name}"
        right_text = (
            f"{theme_prefix} │ SQLite {metrics.sqlite_version} │ "
            f"{metrics.size_human} │ {tables_count}T/{views_count}V "
        )
        self._theme_span = None
        avail_right = rect.right - max(x + 1, center_x + len(clock) + 2) - 1
        if avail_right >= 14:
            clipped = renderer.clip(right_text, avail_right)
            rx = rect.right - len(clipped) - 1
            renderer.put_str(rect.y, rx, clipped, role=ColorRole.MUTED)
            self._theme_span = (rect.y, rx, rx + min(len(theme_prefix), len(clipped)) - 1)


class BottomStatusBarWidget(Widget):
    """Compact dark btop footer strip with accented hotkeys and transient status messages."""

    def __init__(self, state: StateStore) -> None:
        self._state = state
        self._theme_span: tuple[int, int, int] | None = None
        self.vim_mode_getter: object | None = None

    def hit_test_theme(self, y: int, x: int) -> bool:
        if self._theme_span is None:
            return False
        ty, x1, x2 = self._theme_span
        return y == ty and x1 <= x <= x2

    def render(self, renderer: SafeRenderer, rect: Rect, *, focused: bool = False) -> None:
        if rect.is_empty:
            return
        renderer.fill_rect(rect, char=" ", role=ColorRole.STATUS_BAR)

        msg = self._state.status_message
        level = self._state.status_level
        if msg and level in ("error", "warn"):
            msg_role = ColorRole.ERROR if level == "error" else ColorRole.WARNING
            full = f" ! {level.upper()}: {msg}"
            renderer.put_str(
                rect.y,
                rect.x,
                renderer.clip(full, rect.width - 1),
                role=msg_role,
                max_width=rect.width - 1,
                bold=True,
            )
            return

        vim_mode = "NORMAL"
        if callable(self.vim_mode_getter):
            vim_mode = str(self.vim_mode_getter())
        hints = KeyMap.hints_for(
            self._state.active_panel,
            sql_insert_mode=self._state.sql_insert_mode,
            editor_mode=self._state.editor_mode,
            vim_mode=vim_mode,
        )

        # Reserve right side for status notification if wide enough
        msg_budget = 0
        if msg and rect.width > 54:
            msg_budget = min(len(msg) + 2, rect.width // 3)
            msg_role = ColorRole.SUCCESS if level == "success" else ColorRole.MUTED
            clipped_msg = renderer.clip(msg, msg_budget)
            mx = rect.right - len(clipped_msg) - 1
            renderer.put_str(rect.y, mx, clipped_msg, role=msg_role, max_width=msg_budget)

        max_x = rect.right - msg_budget - 2
        cx = rect.x + 1
        for hk, label in hints:
            seg_len = len(hk) + 1 + len(label) + 2
            if cx + seg_len > max_x:
                break
            renderer.put_str(rect.y, cx, hk, role=ColorRole.HOTKEY, bold=True)
            cx += len(hk)
            renderer.put_str(rect.y, cx, f" {label}  ", role=ColorRole.MUTED)
            cx += len(label) + 3
