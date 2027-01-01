"""Modal overlay dialogs: Commit SQL Preview, Confirm, Input, Export, and Info/Error."""

from __future__ import annotations

import curses
from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass

from tabula.core.transactions import CommitPreview
from tabula.patterns.strategy import (
    DmlPreviewStrategy,
    InlineLiteralSqlDmlStrategy,
    ParameterizedSqlDmlStrategy,
)
from tabula.ui.layout import LayoutRects
from tabula.ui.renderer import Rect, SafeRenderer
from tabula.ui.theme import ColorRole


@dataclass(frozen=True)
class ModalResult:
    """Structured return payload when a modal closes."""

    confirmed: bool
    value: str | None = None
    is_null: bool = False
    selected_option: str | None = None


class Modal(ABC):
    """Base overlay dialog."""

    @property
    @abstractmethod
    def title(self) -> str:
        """Title rendered on the modal frame."""

    @abstractmethod
    def handle_key(self, key: int) -> ModalResult | None:
        """Process a key event. Returns ModalResult when closed, or None to stay open."""

    @abstractmethod
    def render(self, renderer: SafeRenderer, layout: LayoutRects) -> None:
        """Render the modal centered on screen."""


class CommitPreviewModal(Modal):
    """Displays staged SQL statements, counts, and warnings prior to COMMIT."""

    def __init__(self, preview: CommitPreview) -> None:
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
                f"Impact: {p.total_rows} row(s)  |  "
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

    def render(self, renderer: SafeRenderer, layout: LayoutRects) -> None:
        rect = layout.centered_modal(
            preferred_height=min(24, max(12, layout.height - 4)),
            preferred_width=min(92, max(50, layout.width - 6)),
        )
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

        renderer.put_hline(inner.bottom - 2, inner.x, inner.width, role=ColorRole.BORDER)
        footer = "[Enter/y] Commit   [p] Toggle SQL Style   [j/k] Scroll   [Esc/n] Cancel"
        renderer.put_str(
            inner.bottom - 1,
            inner.x,
            renderer.clip(footer, inner.width),
            role=ColorRole.HEADER,
            max_width=inner.width,
        )


class ConfirmModal(Modal):
    """Simple Yes/No confirmation modal."""

    def __init__(self, title: str, message: str, *, danger: bool = False) -> None:
        self._title = title
        self._message = message
        self._danger = danger

    @property
    def title(self) -> str:
        return self._title

    def handle_key(self, key: int) -> ModalResult | None:
        if key in (10, 13, curses.KEY_ENTER, ord("y"), ord("Y")):
            return ModalResult(confirmed=True)
        if key in (27, ord("n"), ord("N"), ord("q")):
            return ModalResult(confirmed=False)
        return None

    def render(self, renderer: SafeRenderer, layout: LayoutRects) -> None:
        msg_lines = self._message.splitlines() or [""]
        rect = layout.centered_modal(
            preferred_height=len(msg_lines) + 6,
            preferred_width=min(70, max(44, max(len(line) for line in msg_lines) + 6)),
        )
        inner = renderer.draw_titled_box(
            rect,
            self._title,
            focused=True,
            border_role=ColorRole.ERROR if self._danger else ColorRole.MODAL_BORDER,
            fill_interior=True,
        )
        for i, line in enumerate(msg_lines):
            if i >= max(0, inner.height - 2):
                break
            renderer.put_str(
                inner.y + i,
                inner.x,
                renderer.clip(line, inner.width),
                role=ColorRole.WARNING if self._danger else ColorRole.DEFAULT,
                max_width=inner.width,
            )
        if inner.height >= 2:
            renderer.put_str(
                inner.bottom - 1,
                inner.x,
                renderer.clip("[Enter/y] Confirm   [Esc/n] Cancel", inner.width),
                role=ColorRole.HEADER,
                max_width=inner.width,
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


class ExportModal(Modal):
    """Modal selecting export strategy (CSV/TSV/JSON/SQL) and output path."""

    def __init__(self, formats: Sequence[str], default_stem: str = "export") -> None:
        self._formats = list(formats) or ["CSV"]
        self._fmt_idx = 0
        self._stem = default_stem
        self._path = f"{default_stem}.{self._formats[0].lower()}"
        self._cursor = len(self._path)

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

    def render(self, renderer: SafeRenderer, layout: LayoutRects) -> None:
        rect = layout.centered_modal(preferred_height=10, preferred_width=min(74, layout.width - 6))
        inner = renderer.draw_titled_box(
            rect,
            self.title,
            focused=True,
            border_role=ColorRole.MODAL_BORDER,
            fill_interior=True,
        )
        if inner.height < 5:
            return

        renderer.put_str(inner.y, inner.x, "Format (Tab to switch):", role=ColorRole.HEADER)
        cx = inner.x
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

    def render(self, renderer: SafeRenderer, layout: LayoutRects) -> None:
        pref_h = min(max(9, len(self._lines) + 5), max(9, layout.height - 4))
        pref_w = min(84, max(48, layout.width - 6))
        rect = layout.centered_modal(preferred_height=pref_h, preferred_width=pref_w)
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
