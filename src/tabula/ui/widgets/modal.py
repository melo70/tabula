"""Modal overlay dialogs: Record Viewer, Commit Preview, Confirm, Input, Replace, Theme Picker, Export, and Info."""

from __future__ import annotations

import curses
from abc import ABC, abstractmethod
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from tabula.core.transactions import CommitPreview
from tabula.patterns.strategy import (
    DmlPreviewStrategy,
    InlineLiteralSqlDmlStrategy,
    ParameterizedSqlDmlStrategy,
)
from tabula.ui.layout import LayoutRects
from tabula.ui.renderer import BorderPill, Rect, SafeRenderer
from tabula.ui.theme import ColorRole, ThemePalette


@dataclass(frozen=True)
class ModalResult:
    """Structured return payload when a modal closes."""

    confirmed: bool
    value: str | None = None
    is_null: bool = False
    selected_option: str | None = None
    secondary_value: str | None = None


class Modal(ABC):
    """Base overlay dialog with keyboard and mouse support."""

    def __init__(self) -> None:
        self._last_rect: Rect | None = None

    @property
    @abstractmethod
    def title(self) -> str:
        """Title rendered on the modal frame."""

    @abstractmethod
    def handle_key(self, key: int) -> ModalResult | None:
        """Process a key event. Returns ModalResult when closed, or None to stay open."""

    def handle_mouse(self, y: int, x: int, bstate: int) -> ModalResult | None:
        """Process a mouse event inside or outside the modal. Clicking outside closes safely."""
        if self._last_rect is not None and not _point_in_rect(self._last_rect, y, x):
            if bstate & (curses.BUTTON1_CLICKED | curses.BUTTON1_PRESSED | curses.BUTTON1_DOUBLE_CLICKED):
                return self.handle_key(27)
        return None

    @abstractmethod
    def render(self, renderer: SafeRenderer, layout: LayoutRects) -> None:
        """Render the modal centered on screen."""


def _point_in_rect(rect: Rect, y: int, x: int) -> bool:
    return rect.y <= y < rect.bottom and rect.x <= x < rect.right


class RecordDetailModal(Modal):
    """Navigable 2-column vertical-bar Record Inspector modal (Field │ Value)."""

    def __init__(
        self,
        title: str,
        fields: Sequence[tuple[str, str, str]],
        *,
        initial_index: int = 0,
        editable: bool = False,
    ) -> None:
        super().__init__()
        self._title = title
        # Each entry: (column_name, formatted_value, stage_tag)
        self._fields = list(fields)
        self._editable = editable
        self._cursor = max(0, min(initial_index, max(0, len(self._fields) - 1)))
        self._scroll = 0
        self._val_scroll = 0
        self._last_body_rect: Rect | None = None

    @property
    def title(self) -> str:
        return self._title

    @property
    def selected_field_index(self) -> int:
        return self._cursor

    @property
    def selected_field(self) -> tuple[str, str, str] | None:
        if 0 <= self._cursor < len(self._fields):
            return self._fields[self._cursor]
        return None

    def handle_key(self, key: int) -> ModalResult | None:
        if key in (27, ord("q"), ord("v")):
            return ModalResult(confirmed=False)
        if key in (curses.KEY_DOWN, ord("j")):
            if self._fields:
                self._cursor = min(len(self._fields) - 1, self._cursor + 1)
                self._val_scroll = 0
            return None
        if key in (curses.KEY_UP, ord("k")):
            if self._fields:
                self._cursor = max(0, self._cursor - 1)
                self._val_scroll = 0
            return None
        if key == curses.KEY_NPAGE:
            if self._fields:
                self._cursor = min(len(self._fields) - 1, self._cursor + 8)
                self._val_scroll = 0
            return None
        if key == curses.KEY_PPAGE:
            if self._fields:
                self._cursor = max(0, self._cursor - 8)
                self._val_scroll = 0
            return None
        if key in (curses.KEY_HOME, ord("g")):
            self._cursor = 0
            self._val_scroll = 0
            return None
        if key in (curses.KEY_END, ord("G")) and self._fields:
            self._cursor = len(self._fields) - 1
            self._val_scroll = 0
            return None
        if key in (curses.KEY_RIGHT, ord("l")):
            self._val_scroll += 4
            return None
        if key in (curses.KEY_LEFT, ord("h")):
            self._val_scroll = max(0, self._val_scroll - 4)
            return None
        if key == ord("y") and self.selected_field is not None:
            col_name, val_str, _ = self.selected_field
            return ModalResult(
                confirmed=True,
                selected_option="copy",
                value=val_str,
                secondary_value=col_name,
            )
        if key in (ord("e"), 10, 13, curses.KEY_ENTER) and self.selected_field is not None:
            if self._editable:
                col_name, _, _ = self.selected_field
                return ModalResult(
                    confirmed=True,
                    selected_option="edit",
                    value=col_name,
                )
            if key in (10, 13, curses.KEY_ENTER):
                return ModalResult(confirmed=False)
        return None

    def handle_mouse(self, y: int, x: int, bstate: int) -> ModalResult | None:
        if bstate & curses.BUTTON4_PRESSED:
            return self.handle_key(curses.KEY_UP)
        if bstate & curses.BUTTON5_PRESSED:
            return self.handle_key(curses.KEY_DOWN)
        if self._last_rect is not None and not _point_in_rect(self._last_rect, y, x):
            if bstate & (curses.BUTTON1_CLICKED | curses.BUTTON1_PRESSED | curses.BUTTON1_DOUBLE_CLICKED):
                return ModalResult(confirmed=False)
            return None
        if self._last_body_rect is not None and _point_in_rect(self._last_body_rect, y, x):
            idx = self._scroll + (y - self._last_body_rect.y)
            if 0 <= idx < len(self._fields):
                self._cursor = idx
                self._val_scroll = 0
                if (bstate & curses.BUTTON1_DOUBLE_CLICKED) and self._editable:
                    return ModalResult(
                        confirmed=True,
                        selected_option="edit",
                        value=self._fields[idx][0],
                    )
        return None

    def render(self, renderer: SafeRenderer, layout: LayoutRects) -> None:
        pref_h = min(max(9, len(self._fields) + 6), max(9, layout.height - 4))
        pref_w = min(92, max(54, layout.width - 8))
        rect = layout.centered_modal(preferred_height=pref_h, preferred_width=pref_w)
        self._last_rect = rect

        counter = f"{self._cursor + 1}/{len(self._fields)}" if self._fields else "0/0"
        inner = renderer.draw_btop_card(
            rect,
            top_left=(BorderPill("", self._title, active=True),),
            top_right=(BorderPill("", counter, active=True),),
            focused=True,
            border_role=ColorRole.MODAL_BORDER,
            fill_interior=True,
        )
        if inner.height < 4 or inner.width < 12:
            self._last_body_rect = None
            return

        max_name = max((len(f[0]) for f in self._fields), default=8)
        field_col_w = max(10, min(26, max_name + 2, inner.width // 3))
        sep_x = inner.x + 2 + field_col_w  # 2-char pointer gutter + field column
        val_x = sep_x + 2
        val_w = max(4, inner.right - val_x)

        # Row 0: Header ("Field" │ "Value")
        renderer.put_str(
            inner.y,
            inner.x + 2,
            renderer.clip("Field", field_col_w),
            role=ColorRole.HEADER,
            max_width=field_col_w,
            bold=True,
        )
        renderer.put_str(inner.y, sep_x, renderer.box.v, role=ColorRole.MODAL_BORDER, max_width=1)
        renderer.put_str(
            inner.y,
            val_x,
            renderer.clip("Value", val_w),
            role=ColorRole.HEADER,
            max_width=val_w,
            bold=True,
        )

        # Row 1: Closed horizontal header divider with ┼ junction at sep_x
        renderer.draw_closed_h_divider(
            inner.y + 1,
            rect.x,
            rect.width,
            role=ColorRole.MODAL_BORDER,
            cross_xs=(sep_x,),
        )

        body_y = inner.y + 2
        body_h = max(1, inner.height - 4)
        self._last_body_rect = Rect(y=body_y, x=inner.x, height=body_h, width=inner.width)

        if self._cursor < self._scroll:
            self._scroll = self._cursor
        elif self._cursor >= self._scroll + body_h:
            self._scroll = self._cursor - body_h + 1

        for offset in range(body_h):
            idx = self._scroll + offset
            y = body_y + offset
            if idx >= len(self._fields):
                # Keep vertical bar continuous across empty rows too
                renderer.put_str(y, sep_x, renderer.box.v, role=ColorRole.MODAL_BORDER, max_width=1)
                continue

            col_name, val_str, tag = self._fields[idx]
            is_cur = idx == self._cursor
            is_odd = (idx % 2) == 1

            row_bg_role = (
                ColorRole.ROW_SELECTED
                if is_cur
                else (ColorRole.ROW_ODD if is_odd else ColorRole.ROW_EVEN)
            )
            renderer.put_str(y, inner.x, " " * inner.width, role=row_bg_role, max_width=inner.width)

            ptr = renderer.box.pointer if is_cur else " "
            renderer.put_str(
                y,
                inner.x,
                f"{ptr} ",
                role=ColorRole.ROW_SELECTED if is_cur else row_bg_role,
                max_width=2,
                bold=is_cur,
            )

            name_role = (
                ColorRole.ROW_SELECTED
                if is_cur
                else (ColorRole.COL_PRIMARY_ODD if is_odd else ColorRole.COL_PRIMARY_EVEN)
            )
            renderer.put_str(
                y,
                inner.x + 2,
                renderer.clip(col_name, field_col_w - 1),
                role=name_role,
                max_width=field_col_w - 1,
                bold=is_cur,
            )

            # Vertical bar separating Field │ Value
            renderer.put_str(
                y,
                sep_x,
                renderer.box.v,
                role=ColorRole.ROW_SELECTED if is_cur else ColorRole.MODAL_BORDER,
                max_width=1,
            )

            full_val = f"{val_str}{tag}"
            if is_cur and self._val_scroll > 0:
                shown_val = full_val[self._val_scroll :] if self._val_scroll < len(full_val) else ""
            else:
                shown_val = full_val

            if is_cur:
                val_role = ColorRole.ROW_SELECTED
            elif tag.strip() == "[+]":
                val_role = ColorRole.STAGED_INSERT
            elif tag.strip() == "[~]":
                val_role = ColorRole.STAGED_UPDATE
            elif val_str == "NULL":
                val_role = ColorRole.COL_NULL_ODD if is_odd else ColorRole.COL_NULL_EVEN
            else:
                val_role = row_bg_role

            renderer.put_str(
                y,
                val_x,
                renderer.clip(shown_val, val_w),
                role=val_role,
                max_width=val_w,
                bold=is_cur,
            )

        # Closed footer divider with ┴ junction ending the vertical bar cleanly
        renderer.draw_closed_h_divider(
            inner.bottom - 2,
            rect.x,
            rect.width,
            role=ColorRole.MODAL_BORDER,
            up_xs=(sep_x,),
        )
        edit_hint = "  [e/↵] Edit" if self._editable else ""
        footer = f"[↑↓/j/k] Navigate  [←→] Scroll Val{edit_hint}  [y] Copy  [Esc/q] Close"
        renderer.put_str(
            inner.bottom - 1,
            inner.x,
            renderer.clip(footer, inner.width),
            role=ColorRole.MUTED,
            max_width=inner.width,
        )

        # Scrollbar on modal right border if many columns
        renderer.draw_scrollbar(
            rect,
            scroll=self._scroll,
            visible=body_h,
            total=len(self._fields),
            role=ColorRole.MODAL_BORDER,
            thumb_role=ColorRole.HOTKEY,
        )


class CommitPreviewModal(Modal):
    """Displays staged SQL statements, counts, and warnings prior to COMMIT."""

    def __init__(self, preview: CommitPreview) -> None:
        super().__init__()
        self._preview = preview
        self._strategies: tuple[DmlPreviewStrategy, ...] = (
            InlineLiteralSqlDmlStrategy(),
            ParameterizedSqlDmlStrategy(),
        )
        self._strategy_idx: int = 0
        self._scroll: int = 0

    @property
    def title(self) -> str:
        strat = self._strategies[self._strategy_idx].name
        return f"Commit Preview ({strat})"

    def _build_lines(self) -> list[tuple[str, ColorRole]]:
        p = self._preview
        lines: list[tuple[str, ColorRole]] = [
            (
                f"Impact: {p.total_rows} row(s)  │  "
                f"INSERT: {p.inserts}  UPDATE: {p.updates}  DELETE: {p.deletes}",
                ColorRole.HEADER,
            )
        ]
        if p.warnings:
            lines.append(("", ColorRole.DEFAULT))
            for warn in p.warnings:
                lines.append((f"! WARNING: {warn}", ColorRole.WARNING))
        lines.append(("", ColorRole.DEFAULT))
        script = self._strategies[self._strategy_idx].render_script(p.statements)
        for sql_line in script.splitlines():
            upper = sql_line.strip().upper()
            if upper.startswith(("BEGIN", "COMMIT")):
                role = ColorRole.SQL_KEYWORD
            elif upper.startswith("DELETE"):
                role = ColorRole.STAGED_DELETE
            elif upper.startswith("UPDATE"):
                role = ColorRole.STAGED_UPDATE
            elif upper.startswith("INSERT"):
                role = ColorRole.STAGED_INSERT
            else:
                role = ColorRole.DEFAULT
            lines.append((sql_line, role))
        return lines

    def handle_key(self, key: int) -> ModalResult | None:
        if key in (27, ord("n"), ord("N"), ord("q")):
            return ModalResult(confirmed=False)
        if key in (10, 13, curses.KEY_ENTER, ord("y"), ord("Y")):
            return ModalResult(confirmed=True)
        if key in (ord("p"), ord("P"), 9):
            self._strategy_idx = (self._strategy_idx + 1) % len(self._strategies)
            self._scroll = 0
            return None
        if key in (curses.KEY_DOWN, ord("j")):
            self._scroll += 1
        elif key in (curses.KEY_UP, ord("k")):
            self._scroll = max(0, self._scroll - 1)
        elif key == curses.KEY_NPAGE:
            self._scroll += 8
        elif key == curses.KEY_PPAGE:
            self._scroll = max(0, self._scroll - 8)
        return None

    def handle_mouse(self, y: int, x: int, bstate: int) -> ModalResult | None:
        if bstate & curses.BUTTON4_PRESSED:
            return self.handle_key(curses.KEY_UP)
        if bstate & curses.BUTTON5_PRESSED:
            return self.handle_key(curses.KEY_DOWN)
        return super().handle_mouse(y, x, bstate)

    def render(self, renderer: SafeRenderer, layout: LayoutRects) -> None:
        rect = layout.centered_modal(
            preferred_height=min(24, max(12, layout.height - 4)),
            preferred_width=min(92, max(50, layout.width - 6)),
        )
        self._last_rect = rect
        inner = renderer.draw_titled_box(
            rect,
            self.title,
            focused=True,
            border_role=ColorRole.MODAL_BORDER,
            fill_interior=True,
        )
        if inner.height < 3:
            return

        lines = self._build_lines()
        body_h = inner.height - 2
        max_scroll = max(0, len(lines) - body_h)
        self._scroll = min(self._scroll, max_scroll)

        for offset in range(body_h):
            idx = self._scroll + offset
            if idx >= len(lines):
                break
            text, role = lines[idx]
            renderer.put_str(
                inner.y + offset,
                inner.x,
                renderer.clip(text, inner.width),
                role=role,
                max_width=inner.width,
            )

        renderer.draw_closed_h_divider(
            inner.bottom - 2,
            rect.x,
            rect.width,
            role=ColorRole.MODAL_BORDER,
        )
        footer = "[Enter/y] Commit   [p] Toggle SQL Style   [j/k] Scroll   [Esc/n] Cancel"
        renderer.put_str(
            inner.bottom - 1,
            inner.x,
            renderer.clip(footer, inner.width),
            role=ColorRole.HEADER,
            max_width=inner.width,
        )


class ConfirmModal(Modal):
    """Interactive Yes/No confirmation modal with keyboard arrows/Tab and mouse click buttons."""

    def __init__(
        self,
        title: str,
        message: str,
        *,
        danger: bool = False,
        default_yes: bool = False,
    ) -> None:
        super().__init__()
        self._title = title
        self._message = message
        self._danger = danger
        self._selected_yes: bool = default_yes
        self._yes_rect: Rect | None = None
        self._no_rect: Rect | None = None

    @property
    def title(self) -> str:
        return self._title

    @property
    def is_danger(self) -> bool:
        return self._danger

    @property
    def selected_yes(self) -> bool:
        return self._selected_yes

    def handle_key(self, key: int) -> ModalResult | None:
        if key in (ord("y"), ord("Y")):
            return ModalResult(confirmed=True)
        if key in (27, ord("n"), ord("N")):
            return ModalResult(confirmed=False)
        if key in (curses.KEY_LEFT, ord("h")):
            self._selected_yes = True
            return None
        if key in (curses.KEY_RIGHT, ord("l")):
            self._selected_yes = False
            return None
        if key in (9, curses.KEY_BTAB):
            self._selected_yes = not self._selected_yes
            return None
        if key in (10, 13, curses.KEY_ENTER):
            return ModalResult(confirmed=self._selected_yes)
        return None

    def handle_mouse(self, y: int, x: int, bstate: int) -> ModalResult | None:
        is_left = bool(
            bstate
            & (curses.BUTTON1_CLICKED | curses.BUTTON1_PRESSED | curses.BUTTON1_DOUBLE_CLICKED)
        )
        if is_left:
            if self._yes_rect is not None and _point_in_rect(self._yes_rect, y, x):
                return ModalResult(confirmed=True)
            if self._no_rect is not None and _point_in_rect(self._no_rect, y, x):
                return ModalResult(confirmed=False)
        return super().handle_mouse(y, x, bstate)

    def render(self, renderer: SafeRenderer, layout: LayoutRects) -> None:
        msg_lines = self._message.splitlines() or [""]
        rect = layout.centered_modal(
            preferred_height=len(msg_lines) + 7,
            preferred_width=min(72, max(48, max(len(line) for line in msg_lines) + 8)),
        )
        self._last_rect = rect
        border_role = ColorRole.ERROR if self._danger else ColorRole.MODAL_BORDER
        inner = renderer.draw_titled_box(
            rect,
            self._title,
            focused=True,
            border_role=border_role,
            fill_interior=True,
        )
        self._yes_rect = None
        self._no_rect = None
        if inner.height < 3:
            return

        for i, line in enumerate(msg_lines):
            if i >= max(0, inner.height - 3):
                break
            renderer.put_str(
                inner.y + i,
                inner.x + 1,
                renderer.clip(line, max(1, inner.width - 2)),
                role=ColorRole.WARNING if self._danger else ColorRole.DEFAULT,
                max_width=max(1, inner.width - 2),
                bold=self._danger,
            )

        renderer.draw_closed_h_divider(
            inner.bottom - 3,
            rect.x,
            rect.width,
            role=border_role,
        )

        btn_y = inner.bottom - 2
        yes_lbl = " [ Yes (y) ] "
        no_lbl = " [ No (n) ] "
        gap = 4
        total_w = len(yes_lbl) + gap + len(no_lbl)
        start_x = inner.x + max(0, (inner.width - total_w) // 2)
        yes_x = start_x
        no_x = start_x + len(yes_lbl) + gap

        renderer.put_str(
            btn_y,
            yes_x,
            yes_lbl,
            role=ColorRole.ROW_SELECTED if self._selected_yes else ColorRole.DEFAULT,
            max_width=max(1, inner.right - yes_x),
            bold=self._selected_yes,
        )
        renderer.put_str(
            btn_y,
            no_x,
            no_lbl,
            role=ColorRole.ROW_SELECTED if not self._selected_yes else ColorRole.DEFAULT,
            max_width=max(1, inner.right - no_x),
            bold=not self._selected_yes,
        )
        self._yes_rect = Rect(y=btn_y, x=yes_x, height=1, width=len(yes_lbl))
        self._no_rect = Rect(y=btn_y, x=no_x, height=1, width=len(no_lbl))

        renderer.put_str(
            inner.bottom - 1,
            inner.x + 1,
            renderer.clip("[←→/Tab] Select   [Enter/y] Confirm   [Esc/n] Cancel", max(1, inner.width - 2)),
            role=ColorRole.MUTED,
            max_width=max(1, inner.width - 2),
        )


class InputModal(Modal):
    """Single-line input dialog with optional NULL toggle for cell editing."""

    def __init__(
        self,
        title: str,
        prompt: str,
        initial_value: str = "",
        *,
        allow_null: bool = False,
        is_null: bool = False,
    ) -> None:
        super().__init__()
        self._title = title
        self._prompt = prompt
        self._buffer = initial_value
        self._cursor = len(initial_value)
        self._allow_null = allow_null
        self._is_null = is_null

    @property
    def title(self) -> str:
        return self._title

    def handle_key(self, key: int) -> ModalResult | None:
        if key == 27:  # Esc
            return ModalResult(confirmed=False)
        if key in (10, 13, curses.KEY_ENTER):
            return ModalResult(
                confirmed=True,
                value=None if self._is_null else self._buffer,
                is_null=self._is_null,
            )
        if self._allow_null and key == 14:  # Ctrl+N toggles NULL
            self._is_null = not self._is_null
            return None
        if key == curses.KEY_LEFT:
            self._cursor = max(0, self._cursor - 1)
            return None
        if key == curses.KEY_RIGHT:
            self._cursor = min(len(self._buffer), self._cursor + 1)
            return None
        if key == curses.KEY_HOME:
            self._cursor = 0
            return None
        if key == curses.KEY_END:
            self._cursor = len(self._buffer)
            return None
        if key in (curses.KEY_BACKSPACE, 127, 8):
            self._is_null = False
            if self._cursor > 0:
                self._buffer = self._buffer[: self._cursor - 1] + self._buffer[self._cursor :]
                self._cursor -= 1
            return None
        if key == curses.KEY_DC:
            self._is_null = False
            if self._cursor < len(self._buffer):
                self._buffer = self._buffer[: self._cursor] + self._buffer[self._cursor + 1 :]
            return None
        if 32 <= key <= 126:
            self._is_null = False
            ch = chr(key)
            self._buffer = self._buffer[: self._cursor] + ch + self._buffer[self._cursor :]
            self._cursor += 1
            return None
        return None

    def render(self, renderer: SafeRenderer, layout: LayoutRects) -> None:
        rect = layout.centered_modal(preferred_height=8, preferred_width=min(76, layout.width - 6))
        self._last_rect = rect
        inner = renderer.draw_titled_box(
            rect,
            self._title,
            focused=True,
            border_role=ColorRole.MODAL_BORDER,
            fill_interior=True,
        )
        if inner.height < 3:
            return

        renderer.put_str(
            inner.y,
            inner.x,
            renderer.clip(self._prompt, inner.width),
            role=ColorRole.HEADER,
            max_width=inner.width,
        )

        field_y = inner.y + 2
        if self._is_null:
            renderer.put_str(
                field_y,
                inner.x,
                "<NULL>".ljust(inner.width),
                role=ColorRole.WARNING,
                max_width=inner.width,
                reverse=True,
            )
        else:
            start = max(0, self._cursor - inner.width + 2)
            visible = self._buffer[start : start + inner.width]
            renderer.put_str(
                field_y,
                inner.x,
                visible,
                role=ColorRole.DEFAULT,
                max_width=inner.width,
                pad_width=inner.width,
                reverse=False,
            )
            cx = self._cursor - start
            if 0 <= cx < inner.width:
                ch = self._buffer[self._cursor] if self._cursor < len(self._buffer) else " "
                renderer.put_str(field_y, inner.x + cx, ch, role=ColorRole.SELECTED, max_width=1)

        hint = (
            "[Enter] Apply   [Ctrl+N] Toggle NULL   [Esc] Cancel"
            if self._allow_null
            else "[Enter] Apply   [Esc] Cancel"
        )
        renderer.put_str(
            inner.bottom - 1,
            inner.x,
            renderer.clip(hint, inner.width),
            role=ColorRole.MUTED,
            max_width=inner.width,
        )


class ReplaceModal(Modal):
    """Notepad++-style Find & Replace All dialog with two editable fields."""

    def __init__(self, initial_find: str = "") -> None:
        super().__init__()
        self._find = initial_find
        self._replace = ""
        self._focus_field = 0  # 0 = find, 1 = replace
        self._cursors = [len(initial_find), 0]

    @property
    def title(self) -> str:
        return "Find & Replace (SQL Editor)"

    def _active_buf(self) -> str:
        return self._find if self._focus_field == 0 else self._replace

    def _set_active_buf(self, value: str) -> None:
        if self._focus_field == 0:
            self._find = value
        else:
            self._replace = value

    def handle_key(self, key: int) -> ModalResult | None:
        if key == 27:
            return ModalResult(confirmed=False)
        if key in (10, 13, curses.KEY_ENTER):
            return ModalResult(
                confirmed=True,
                value=self._find,
                secondary_value=self._replace,
            )
        if key in (9, curses.KEY_DOWN, curses.KEY_UP, curses.KEY_BTAB):
            self._focus_field = 1 - self._focus_field
            return None

        buf = self._active_buf()
        cur = self._cursors[self._focus_field]

        if key == curses.KEY_LEFT:
            self._cursors[self._focus_field] = max(0, cur - 1)
            return None
        if key == curses.KEY_RIGHT:
            self._cursors[self._focus_field] = min(len(buf), cur + 1)
            return None
        if key == curses.KEY_HOME:
            self._cursors[self._focus_field] = 0
            return None
        if key == curses.KEY_END:
            self._cursors[self._focus_field] = len(buf)
            return None
        if key in (curses.KEY_BACKSPACE, 127, 8):
            if cur > 0:
                self._set_active_buf(buf[: cur - 1] + buf[cur:])
                self._cursors[self._focus_field] = cur - 1
            return None
        if key == curses.KEY_DC:
            if cur < len(buf):
                self._set_active_buf(buf[:cur] + buf[cur + 1 :])
            return None
        if 32 <= key <= 126:
            ch = chr(key)
            self._set_active_buf(buf[:cur] + ch + buf[cur:])
            self._cursors[self._focus_field] = cur + 1
            return None
        return None

    def render(self, renderer: SafeRenderer, layout: LayoutRects) -> None:
        rect = layout.centered_modal(preferred_height=10, preferred_width=min(74, layout.width - 6))
        self._last_rect = rect
        inner = renderer.draw_titled_box(
            rect,
            self.title,
            focused=True,
            border_role=ColorRole.MODAL_BORDER,
            fill_interior=True,
        )
        if inner.height < 6:
            return

        fields = [
            (0, "Find text:", self._find, inner.y, inner.y + 1),
            (1, "Replace with:", self._replace, inner.y + 3, inner.y + 4),
        ]
        for idx, label, text, ly, fy in fields:
            active = idx == self._focus_field
            renderer.put_str(
                ly,
                inner.x,
                label,
                role=ColorRole.TITLE_ACTIVE if active else ColorRole.HEADER,
                max_width=inner.width,
            )
            cur = self._cursors[idx]
            start = max(0, cur - inner.width + 2)
            vis = text[start : start + inner.width]
            renderer.put_str(
                fy,
                inner.x,
                vis,
                role=ColorRole.POPUP_BG if active else ColorRole.DEFAULT,
                max_width=inner.width,
                pad_width=inner.width,
            )
            if active:
                cx = cur - start
                if 0 <= cx < inner.width:
                    ch = text[cur] if cur < len(text) else " "
                    renderer.put_str(fy, inner.x + cx, ch, role=ColorRole.SELECTED, max_width=1)

        renderer.put_str(
            inner.bottom - 1,
            inner.x,
            renderer.clip("[Enter] Replace All   [Tab] Switch Field   [Esc] Cancel", inner.width),
            role=ColorRole.MUTED,
            max_width=inner.width,
        )


class ThemePickerModal(Modal):
    """Interactive live-preview Theme Selector modal with mouse click support."""

    def __init__(
        self,
        palettes: Sequence[ThemePalette],
        current_key: str,
        *,
        on_preview: Callable[[str], None] | None = None,
    ) -> None:
        super().__init__()
        self._palettes = list(palettes)
        self._original_key = current_key
        self._on_preview = on_preview
        self._idx = 0
        for i, pal in enumerate(self._palettes):
            if pal.key == current_key:
                self._idx = i
                break
        self._scroll = 0
        self._last_list_rect: Rect | None = None

    @property
    def title(self) -> str:
        return f"Select Theme ({len(self._palettes)} themes — Live Preview)"

    def _emit_preview(self) -> None:
        if self._on_preview is not None and self._palettes:
            self._on_preview(self._palettes[self._idx].key)

    def handle_key(self, key: int) -> ModalResult | None:
        if key in (27, ord("q")):
            if self._on_preview is not None:
                self._on_preview(self._original_key)
            return ModalResult(confirmed=False, selected_option=self._original_key)
        if key in (10, 13, curses.KEY_ENTER):
            chosen = self._palettes[self._idx].key if self._palettes else self._original_key
            return ModalResult(confirmed=True, selected_option=chosen)
        if key in (curses.KEY_DOWN, ord("j"), 9):
            if self._palettes:
                self._idx = (self._idx + 1) % len(self._palettes)
                self._emit_preview()
            return None
        if key in (curses.KEY_UP, ord("k"), curses.KEY_BTAB):
            if self._palettes:
                self._idx = (self._idx - 1) % len(self._palettes)
                self._emit_preview()
            return None
        if key in (curses.KEY_HOME, ord("g")):
            self._idx = 0
            self._emit_preview()
            return None
        if key in (curses.KEY_END, ord("G")) and self._palettes:
            self._idx = len(self._palettes) - 1
            self._emit_preview()
            return None
        return None

    def handle_mouse(self, y: int, x: int, bstate: int) -> ModalResult | None:
        if bstate & curses.BUTTON4_PRESSED:
            return self.handle_key(curses.KEY_UP)
        if bstate & curses.BUTTON5_PRESSED:
            return self.handle_key(curses.KEY_DOWN)
        if self._last_rect is not None and not _point_in_rect(self._last_rect, y, x):
            if bstate & (curses.BUTTON1_CLICKED | curses.BUTTON1_PRESSED | curses.BUTTON1_DOUBLE_CLICKED):
                return self.handle_key(27)
            return None
        if self._last_list_rect is not None and _point_in_rect(self._last_list_rect, y, x):
            idx = self._scroll + (y - self._last_list_rect.y)
            if 0 <= idx < len(self._palettes):
                was_same = idx == self._idx
                self._idx = idx
                self._emit_preview()
                if (bstate & curses.BUTTON1_DOUBLE_CLICKED) or (
                    was_same and (bstate & curses.BUTTON1_CLICKED)
                ):
                    return ModalResult(confirmed=True, selected_option=self._palettes[idx].key)
        return None

    def render(self, renderer: SafeRenderer, layout: LayoutRects) -> None:
        pref_h = min(len(self._palettes) + 5, max(10, layout.height - 4))
        pref_w = min(78, max(50, layout.width - 8))
        rect = layout.centered_modal(preferred_height=pref_h, preferred_width=pref_w)
        self._last_rect = rect
        inner = renderer.draw_titled_box(
            rect,
            self.title,
            focused=True,
            border_role=ColorRole.MODAL_BORDER,
            fill_interior=True,
        )
        if inner.height < 3:
            self._last_list_rect = None
            return

        body_h = inner.height - 2
        self._last_list_rect = Rect(y=inner.y, x=inner.x, height=body_h, width=inner.width)
        if self._idx < self._scroll:
            self._scroll = self._idx
        elif self._idx >= self._scroll + body_h:
            self._scroll = self._idx - body_h + 1

        for offset in range(body_h):
            i = self._scroll + offset
            if i >= len(self._palettes):
                break
            pal = self._palettes[i]
            is_sel = i == self._idx
            active_tag = "*" if pal.key == self._original_key else " "
            ptr = renderer.box.pointer if is_sel else " "
            name_col = f"{ptr}{active_tag} {pal.name:<18}"
            line = f"{name_col} │ {pal.description}"
            renderer.put_str(
                inner.y + offset,
                inner.x,
                renderer.clip(line, inner.width),
                role=ColorRole.ROW_SELECTED if is_sel else ColorRole.DEFAULT,
                max_width=inner.width,
                pad_width=inner.width,
                bold=is_sel,
            )

        renderer.draw_closed_h_divider(
            inner.bottom - 2,
            rect.x,
            rect.width,
            role=ColorRole.MODAL_BORDER,
        )
        renderer.put_str(
            inner.bottom - 1,
            inner.x,
            renderer.clip(
                "[Enter/Click] Save & Apply   [↑↓] Live Preview   [Esc] Revert",
                inner.width,
            ),
            role=ColorRole.HEADER,
            max_width=inner.width,
        )


class ExportModal(Modal):
    """Modal selecting export strategy (CSV/TSV/JSON/SQL) and output path."""

    def __init__(self, formats: Sequence[str], default_stem: str = "export") -> None:
        super().__init__()
        self._formats = list(formats) or ["CSV"]
        self._fmt_idx = 0
        self._stem = default_stem
        self._path = f"{default_stem}.{self._formats[0].lower()}"
        self._cursor = len(self._path)
        self._fmt_spans: list[tuple[int, int, int, int]] = []  # (idx, y, x1, x2)

    @property
    def title(self) -> str:
        return "Export Data Grid"

    def _sync_extension(self) -> None:
        ext = f".{self._formats[self._fmt_idx].lower()}"
        for fmt in self._formats:
            old_ext = f".{fmt.lower()}"
            if self._path.endswith(old_ext):
                self._path = self._path[: -len(old_ext)] + ext
                self._cursor = len(self._path)
                return

    def handle_key(self, key: int) -> ModalResult | None:
        if key == 27:
            return ModalResult(confirmed=False)
        if key in (10, 13, curses.KEY_ENTER):
            return ModalResult(
                confirmed=True,
                value=self._path.strip(),
                selected_option=self._formats[self._fmt_idx],
            )
        if key in (9, curses.KEY_DOWN):
            self._fmt_idx = (self._fmt_idx + 1) % len(self._formats)
            self._sync_extension()
            return None
        if key in (curses.KEY_BTAB, curses.KEY_UP):
            self._fmt_idx = (self._fmt_idx - 1) % len(self._formats)
            self._sync_extension()
            return None
        if key == curses.KEY_LEFT:
            self._cursor = max(0, self._cursor - 1)
            return None
        if key == curses.KEY_RIGHT:
            self._cursor = min(len(self._path), self._cursor + 1)
            return None
        if key in (curses.KEY_BACKSPACE, 127, 8):
            if self._cursor > 0:
                self._path = self._path[: self._cursor - 1] + self._path[self._cursor :]
                self._cursor -= 1
            return None
        if 32 <= key <= 126:
            ch = chr(key)
            self._path = self._path[: self._cursor] + ch + self._path[self._cursor :]
            self._cursor += 1
            return None
        return None

    def handle_mouse(self, y: int, x: int, bstate: int) -> ModalResult | None:
        if bstate & (curses.BUTTON1_CLICKED | curses.BUTTON1_PRESSED):
            for idx, fy, x1, x2 in self._fmt_spans:
                if y == fy and x1 <= x <= x2:
                    self._fmt_idx = idx
                    self._sync_extension()
                    return None
        return super().handle_mouse(y, x, bstate)

    def render(self, renderer: SafeRenderer, layout: LayoutRects) -> None:
        rect = layout.centered_modal(preferred_height=10, preferred_width=min(74, layout.width - 6))
        self._last_rect = rect
        inner = renderer.draw_titled_box(
            rect,
            self.title,
            focused=True,
            border_role=ColorRole.MODAL_BORDER,
            fill_interior=True,
        )
        if inner.height < 5:
            return

        renderer.put_str(inner.y, inner.x, "Format (Tab or click to switch):", role=ColorRole.HEADER)
        cx = inner.x
        self._fmt_spans = []
        for i, fmt in enumerate(self._formats):
            active = i == self._fmt_idx
            pill = f" {fmt} "
            renderer.put_str(
                inner.y + 1,
                cx,
                pill,
                role=ColorRole.SELECTED if active else ColorRole.MUTED,
                max_width=max(0, inner.right - cx),
            )
            self._fmt_spans.append((i, inner.y + 1, cx, cx + len(pill) - 1))
            cx += len(pill) + 1

        renderer.put_str(inner.y + 3, inner.x, "Output file path:", role=ColorRole.HEADER)
        start = max(0, self._cursor - inner.width + 2)
        visible = self._path[start : start + inner.width]
        renderer.put_str(
            inner.y + 4,
            inner.x,
            visible,
            role=ColorRole.DEFAULT,
            max_width=inner.width,
            pad_width=inner.width,
        )
        cur_x = self._cursor - start
        if 0 <= cur_x < inner.width:
            ch = self._path[self._cursor] if self._cursor < len(self._path) else " "
            renderer.put_str(inner.y + 4, inner.x + cur_x, ch, role=ColorRole.SELECTED, max_width=1)

        renderer.put_str(
            inner.bottom - 1,
            inner.x,
            renderer.clip("[Enter] Export   [Tab] Format   [Esc] Cancel", inner.width),
            role=ColorRole.MUTED,
            max_width=inner.width,
        )


class TextModal(Modal):
    """Scrollable read-only modal for SQL errors, help, and integrity reports."""

    def __init__(
        self,
        title: str,
        lines: Sequence[str],
        *,
        is_error: bool = False,
    ) -> None:
        super().__init__()
        self._title = title
        self._lines = list(lines) or [""]
        self._is_error = is_error
        self._scroll = 0

    @property
    def title(self) -> str:
        return self._title

    def handle_key(self, key: int) -> ModalResult | None:
        if key in (27, 10, 13, curses.KEY_ENTER, ord("q"), ord("?")):
            return ModalResult(confirmed=True)
        if key in (curses.KEY_DOWN, ord("j")):
            self._scroll += 1
        elif key in (curses.KEY_UP, ord("k")):
            self._scroll = max(0, self._scroll - 1)
        elif key == curses.KEY_NPAGE:
            self._scroll += 8
        elif key == curses.KEY_PPAGE:
            self._scroll = max(0, self._scroll - 8)
        return None

    def handle_mouse(self, y: int, x: int, bstate: int) -> ModalResult | None:
        if bstate & curses.BUTTON4_PRESSED:
            return self.handle_key(curses.KEY_UP)
        if bstate & curses.BUTTON5_PRESSED:
            return self.handle_key(curses.KEY_DOWN)
        return super().handle_mouse(y, x, bstate)

    def render(self, renderer: SafeRenderer, layout: LayoutRects) -> None:
        pref_h = min(max(9, len(self._lines) + 5), max(9, layout.height - 4))
        pref_w = min(86, max(48, layout.width - 6))
        rect = layout.centered_modal(preferred_height=pref_h, preferred_width=pref_w)
        self._last_rect = rect
        inner = renderer.draw_titled_box(
            rect,
            self._title,
            focused=True,
            border_role=ColorRole.ERROR if self._is_error else ColorRole.MODAL_BORDER,
            fill_interior=True,
        )
        if inner.height < 2:
            return
        body_h = max(1, inner.height - 2)
        max_scroll = max(0, len(self._lines) - body_h)
        self._scroll = min(self._scroll, max_scroll)
        role = ColorRole.ERROR if self._is_error else ColorRole.DEFAULT
        for offset in range(body_h):
            idx = self._scroll + offset
            if idx >= len(self._lines):
                break
            renderer.put_str(
                inner.y + offset,
                inner.x,
                renderer.clip(self._lines[idx], inner.width),
                role=role,
                max_width=inner.width,
            )
        renderer.put_str(
            inner.bottom - 1,
            inner.x,
            renderer.clip("[Enter/Esc/q] Close   [j/k] Scroll", inner.width),
            role=ColorRole.MUTED,
            max_width=inner.width,
        )


class HelpModal(Modal):
    """btop-style navigable 2-column Help modal separated by a vertical bar (Command │ Description)."""

    def __init__(
        self,
        title: str,
        entries: Sequence[tuple[str, str, bool]],
    ) -> None:
        super().__init__()
        self._title = title
        # Each entry: (command_or_section, description, is_section)
        self._entries = list(entries)
        self._selectable: list[int] = [
            i for i, (_, _, is_sec) in enumerate(self._entries) if not is_sec
        ]
        self._cursor: int = self._selectable[0] if self._selectable else 0
        self._scroll: int = 0
        self._desc_scroll: int = 0
        self._last_body_rect: Rect | None = None

    @property
    def title(self) -> str:
        return self._title

    @property
    def selected_index(self) -> int:
        return self._cursor

    @property
    def selected_entry(self) -> tuple[str, str, bool] | None:
        if 0 <= self._cursor < len(self._entries):
            return self._entries[self._cursor]
        return None

    def _move_cursor(self, step: int) -> None:
        if not self._selectable:
            return
        try:
            pos = self._selectable.index(self._cursor)
        except ValueError:
            pos = 0
        new_pos = max(0, min(len(self._selectable) - 1, pos + step))
        self._cursor = self._selectable[new_pos]
        self._desc_scroll = 0

    def handle_key(self, key: int) -> ModalResult | None:
        if key in (27, 10, 13, curses.KEY_ENTER, ord("q"), ord("?"), curses.KEY_F1):
            return ModalResult(confirmed=True)
        if key in (curses.KEY_DOWN, ord("j")):
            self._move_cursor(1)
        elif key in (curses.KEY_UP, ord("k")):
            self._move_cursor(-1)
        elif key == curses.KEY_NPAGE:
            self._move_cursor(8)
        elif key == curses.KEY_PPAGE:
            self._move_cursor(-8)
        elif key in (curses.KEY_HOME, ord("g")):
            if self._selectable:
                self._cursor = self._selectable[0]
                self._scroll = 0
                self._desc_scroll = 0
        elif key in (curses.KEY_END, ord("G")):
            if self._selectable:
                self._cursor = self._selectable[-1]
                self._desc_scroll = 0
        elif key in (curses.KEY_RIGHT, ord("l")):
            self._desc_scroll += 4
        elif key in (curses.KEY_LEFT, ord("h")):
            self._desc_scroll = max(0, self._desc_scroll - 4)
        return None

    def handle_mouse(self, y: int, x: int, bstate: int) -> ModalResult | None:
        if bstate & getattr(curses, "BUTTON4_PRESSED", 0):
            return self.handle_key(curses.KEY_UP)
        if bstate & getattr(curses, "BUTTON5_PRESSED", 0):
            return self.handle_key(curses.KEY_DOWN)
        if self._last_rect is not None and not _point_in_rect(self._last_rect, y, x):
            if bstate & (curses.BUTTON1_CLICKED | curses.BUTTON1_PRESSED | curses.BUTTON1_DOUBLE_CLICKED):
                return ModalResult(confirmed=True)
            return None
        if self._last_body_rect is not None and _point_in_rect(self._last_body_rect, y, x):
            idx = self._scroll + (y - self._last_body_rect.y)
            if 0 <= idx < len(self._entries) and not self._entries[idx][2]:
                self._cursor = idx
                self._desc_scroll = 0
        return None

    def render(self, renderer: SafeRenderer, layout: LayoutRects) -> None:
        pref_h = min(max(12, len(self._entries) + 6), max(12, layout.height - 2))
        pref_w = min(104, max(60, layout.width - 6))
        rect = layout.centered_modal(preferred_height=pref_h, preferred_width=pref_w)
        self._last_rect = rect

        sel_pos = (self._selectable.index(self._cursor) + 1) if self._cursor in self._selectable else 0
        counter = f"{sel_pos}/{len(self._selectable)}" if self._selectable else "0/0"
        inner = renderer.draw_btop_card(
            rect,
            top_left=(BorderPill("", self._title, active=True),),
            top_right=(BorderPill("", counter, active=True),),
            focused=True,
            border_role=ColorRole.MODAL_BORDER,
            fill_interior=True,
        )
        if inner.height < 5 or inner.width < 16:
            self._last_body_rect = None
            return

        max_cmd = max((len(cmd) for cmd, _, is_sec in self._entries if not is_sec), default=12)
        cmd_col_w = max(14, min(24, max_cmd + 2, inner.width // 3))
        sep_x = inner.x + 2 + cmd_col_w
        desc_x = sep_x + 2
        desc_w = max(6, inner.right - desc_x)

        # Header row: Command │ Description
        renderer.put_str(
            inner.y,
            inner.x + 2,
            renderer.clip("Command", cmd_col_w),
            role=ColorRole.HEADER,
            max_width=cmd_col_w,
            bold=True,
        )
        renderer.put_str(inner.y, sep_x, renderer.box.v, role=ColorRole.MODAL_BORDER, max_width=1)
        renderer.put_str(
            inner.y,
            desc_x,
            renderer.clip("Description", desc_w),
            role=ColorRole.HEADER,
            max_width=desc_w,
            bold=True,
        )

        # Closed horizontal divider with ┼ junction at sep_x
        renderer.draw_closed_h_divider(
            inner.y + 1,
            rect.x,
            rect.width,
            role=ColorRole.MODAL_BORDER,
            cross_xs=(sep_x,),
        )

        body_y = inner.y + 2
        body_h = max(1, inner.height - 4)
        self._last_body_rect = Rect(y=body_y, x=inner.x, height=body_h, width=inner.width)

        # Keep active row (and its section header when at top) visible
        if self._cursor < self._scroll:
            self._scroll = max(0, self._cursor - (1 if self._cursor > 0 and self._entries[self._cursor - 1][2] else 0))
        elif self._cursor >= self._scroll + body_h:
            self._scroll = self._cursor - body_h + 1
        max_scroll = max(0, len(self._entries) - body_h)
        self._scroll = max(0, min(self._scroll, max_scroll))

        for offset in range(body_h):
            idx = self._scroll + offset
            y = body_y + offset
            if idx >= len(self._entries):
                renderer.put_str(y, sep_x, renderer.box.v, role=ColorRole.MODAL_BORDER, max_width=1)
                continue

            cmd_text, desc_text, is_section = self._entries[idx]
            if is_section:
                renderer.put_str(
                    y,
                    inner.x,
                    " " * inner.width,
                    role=ColorRole.DEFAULT,
                    max_width=inner.width,
                )
                renderer.put_str(
                    y,
                    inner.x + 1,
                    renderer.clip(cmd_text, max(1, sep_x - inner.x - 1)),
                    role=ColorRole.TITLE_ACTIVE,
                    max_width=max(1, sep_x - inner.x - 1),
                    bold=True,
                )
                renderer.put_str(y, sep_x, renderer.box.v, role=ColorRole.MODAL_BORDER, max_width=1)
                if desc_text:
                    renderer.put_str(
                        y,
                        desc_x,
                        renderer.clip(desc_text, desc_w),
                        role=ColorRole.MUTED,
                        max_width=desc_w,
                    )
                continue

            is_cur = idx == self._cursor
            is_odd = (idx % 2) == 1
            row_bg = (
                ColorRole.ROW_SELECTED
                if is_cur
                else (ColorRole.ROW_ODD if is_odd else ColorRole.ROW_EVEN)
            )
            renderer.put_str(y, inner.x, " " * inner.width, role=row_bg, max_width=inner.width)

            ptr = renderer.box.pointer if is_cur else " "
            renderer.put_str(
                y,
                inner.x,
                f"{ptr} ",
                role=ColorRole.ROW_SELECTED if is_cur else row_bg,
                max_width=2,
                bold=is_cur,
            )

            cmd_role = ColorRole.ROW_SELECTED if is_cur else ColorRole.HOTKEY
            renderer.put_str(
                y,
                inner.x + 2,
                renderer.clip(cmd_text, cmd_col_w - 1),
                role=cmd_role,
                max_width=cmd_col_w - 1,
                bold=True,
            )

            # Vertical bar separating Command │ Description
            renderer.put_str(
                y,
                sep_x,
                renderer.box.v,
                role=ColorRole.ROW_SELECTED if is_cur else ColorRole.MODAL_BORDER,
                max_width=1,
            )

            shown_desc = (
                desc_text[self._desc_scroll :]
                if (is_cur and self._desc_scroll < len(desc_text))
                else ("" if is_cur and self._desc_scroll > 0 else desc_text)
            )
            renderer.put_str(
                y,
                desc_x,
                renderer.clip(shown_desc, desc_w),
                role=ColorRole.ROW_SELECTED if is_cur else row_bg,
                max_width=desc_w,
                bold=is_cur,
            )

        # Closed footer divider with ┴ junction ending the vertical bar cleanly
        renderer.draw_closed_h_divider(
            inner.bottom - 2,
            rect.x,
            rect.width,
            role=ColorRole.MODAL_BORDER,
            up_xs=(sep_x,),
        )
        footer = "[↑↓/j/k] Navigate  [PgUp/PgDn] Page  [←→] Scroll Desc  [Esc/q/↵] Close"
        renderer.put_str(
            inner.bottom - 1,
            inner.x,
            renderer.clip(footer, inner.width),
            role=ColorRole.MUTED,
            max_width=inner.width,
        )
        renderer.draw_scrollbar(
            rect,
            scroll=self._scroll,
            visible=body_h,
            total=len(self._entries),
            role=ColorRole.MODAL_BORDER,
            thumb_role=ColorRole.HOTKEY,
        )
