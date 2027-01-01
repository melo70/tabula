"""Bounds-checked curses rendering layer with btop rounded boxes and closed junctions."""

from __future__ import annotations

import curses
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Protocol

from tabula.ui.theme import ColorRole, Theme


@dataclass(frozen=True)
class Rect:
    """Screen-space rectangle (0-indexed row ``y``, column ``x``)."""

    y: int
    x: int
    height: int
    width: int

    @property
    def bottom(self) -> int:
        return self.y + self.height

    @property
    def right(self) -> int:
        return self.x + self.width

    @property
    def is_empty(self) -> bool:
        return self.height <= 0 or self.width <= 0

    def inner(self, pad_y: int = 1, pad_x: int = 1) -> Rect:
        """Return an inset rectangle clamped to non-negative dimensions."""
        return Rect(
            y=self.y + pad_y,
            x=self.x + pad_x,
            height=max(0, self.height - 2 * pad_y),
            width=max(0, self.width - 2 * pad_x),
        )


@dataclass(frozen=True)
class BoxChars:
    """Characters used for panel borders, rounded corners, and closed junctions."""

    tl: str
    tr: str
    bl: str
    br: str
    h: str
    v: str
    t_down: str
    t_up: str
    t_right: str
    t_left: str
    cross: str
    ellipsis: str
    pointer: str


# btop-inspired rounded corners with seamless box-drawing junctions
UNICODE_BOX = BoxChars(
    tl="╭",
    tr="╮",
    bl="╰",
    br="╯",
    h="─",
    v="│",
    t_down="┬",
    t_up="┴",
    t_right="├",
    t_left="┤",
    cross="┼",
    ellipsis="…",
    pointer="▸",
)

ASCII_BOX = BoxChars(
    tl="+",
    tr="+",
    bl="+",
    br="+",
    h="-",
    v="|",
    t_down="+",
    t_up="+",
    t_right="+",
    t_left="+",
    cross="+",
    ellipsis="~",
    pointer=">",
)


class WindowProtocol(Protocol):
    """Minimal subset of ``curses.window`` needed by ``SafeRenderer``."""

    def getmaxyx(self) -> tuple[int, int]: ...
    def addstr(self, y: int, x: int, text: str, attr: int = 0) -> None: ...
    def erase(self) -> None: ...
    def noutrefresh(self) -> None: ...


class MemoryWindow:
    """In-memory mock window for headless rendering tests without a TTY."""

    def __init__(self, height: int, width: int) -> None:
        self._height = max(1, height)
        self._width = max(1, width)
        self.buffer: list[list[str]] = [
            [" " for _ in range(self._width)] for _ in range(self._height)
        ]

    def getmaxyx(self) -> tuple[int, int]:
        return (self._height, self._width)

    def addstr(self, y: int, x: int, text: str, attr: int = 0) -> None:
        if y < 0 or y >= self._height or x < 0 or x >= self._width:
            raise curses.error("out of bounds")
        for idx, ch in enumerate(text):
            col = x + idx
            if col >= self._width:
                raise curses.error("right edge overflow")
            if y == self._height - 1 and col == self._width - 1:
                raise curses.error("bottom-right cell")
            self.buffer[y][col] = ch

    def erase(self) -> None:
        for row in self.buffer:
            for i in range(len(row)):
                row[i] = " "

    def noutrefresh(self) -> None:
        return None

    def render_text(self) -> str:
        return "\n".join("".join(row) for row in self.buffer)


def sanitize_single_line(text: str) -> str:
    """Replace control characters and newlines so curses never shifts lines unexpectedly."""
    cleaned = text.replace("\r\n", " ").replace("\n", " ").replace("\r", " ").replace("\t", "    ")
    return "".join(ch if ch.isprintable() else " " for ch in cleaned)


class SafeRenderer:
    """Safe, clipping-enforced drawing wrapper over a curses window."""

    def __init__(
        self,
        window: WindowProtocol,
        theme: Theme,
        *,
        ascii_borders: bool = False,
    ) -> None:
        self._window = window
        self._theme = theme
        self._box = ASCII_BOX if ascii_borders else UNICODE_BOX
        self._height, self._width = window.getmaxyx()

    @property
    def height(self) -> int:
        return self._height

    @property
    def width(self) -> int:
        return self._width

    @property
    def box(self) -> BoxChars:
        return self._box

    @property
    def theme(self) -> Theme:
        return self._theme

    def sync_size(self) -> tuple[int, int]:
        """Refresh cached dimensions from the underlying window."""
        self._height, self._width = self._window.getmaxyx()
        return self._height, self._width

    def clear(self) -> None:
        try:
            self._window.erase()
        except curses.error:
            pass

    def flush(self) -> None:
        try:
            self._window.noutrefresh()
            curses.doupdate()
        except curses.error:
            pass

    def clip(self, text: str, max_width: int) -> str:
        """Sanitize and clip text cleanly to ``max_width`` characters."""
        if max_width <= 0:
            return ""
        clean = sanitize_single_line(text)
        if len(clean) <= max_width:
            return clean
        if max_width == 1:
            return self._box.ellipsis
        return clean[: max_width - 1] + self._box.ellipsis

    def put_str(
        self,
        y: int,
        x: int,
        text: str,
        *,
        role: ColorRole = ColorRole.DEFAULT,
        max_width: int | None = None,
        bold: bool = False,
        reverse: bool = False,
        underline: bool = False,
        dim: bool = False,
        pad_width: int | None = None,
    ) -> None:
        """Write clipped text safely without ever raising ``curses.error``."""
        if self._height <= 0 or self._width <= 0:
            return
        if y < 0 or y >= self._height or x >= self._width:
            return

        clean = sanitize_single_line(text)
        if x < 0:
            clean = clean[-x:]
            if max_width is not None:
                max_width += x
            if pad_width is not None:
                pad_width += x
            x = 0

        avail = self._width - x
        # Avoid bottom-right corner cell where curses raises curses.error
        if y == self._height - 1:
            avail = max(0, avail - 1)
        if max_width is not None:
            avail = min(avail, max(0, max_width))
        if avail <= 0:
            return

        if len(clean) > avail:
            clean = clean[:avail]
        elif pad_width is not None:
            target = min(pad_width, avail)
            if len(clean) < target:
                clean = clean + (" " * (target - len(clean)))

        if not clean:
            return

        attr = self._theme.attr(
            role,
            bold=bold,
            reverse=reverse,
            underline=underline,
            dim=dim,
        )
        try:
            self._window.addstr(y, x, clean, attr)
        except curses.error:
            pass

    def fill_rect(
        self,
        rect: Rect,
        *,
        char: str = " ",
        role: ColorRole = ColorRole.DEFAULT,
        reverse: bool = False,
    ) -> None:
        """Fill a rectangular area with a repeating single character."""
        if rect.is_empty:
            return
        fill_ch = char[0] if char else " "
        line = fill_ch * rect.width
        for row in range(rect.y, rect.bottom):
            self.put_str(
                row,
                rect.x,
                line,
                role=role,
                max_width=rect.width,
                reverse=reverse,
            )

    def put_hline(
        self,
        y: int,
        x: int,
        length: int,
        *,
        char: str | None = None,
        role: ColorRole = ColorRole.BORDER,
    ) -> None:
        if length <= 0:
            return
        ch = char if char is not None else self._box.h
        self.put_str(y, x, ch * length, role=role, max_width=length)

    def draw_closed_h_divider(
        self,
        y: int,
        panel_x: int,
        panel_width: int,
        *,
        role: ColorRole = ColorRole.BORDER,
        cross_xs: Iterable[int] = (),
        up_xs: Iterable[int] = (),
        down_xs: Iterable[int] = (),
    ) -> None:
        """Draw a horizontal divider closed into the left/right panel borders (├────┼────┤)."""
        if panel_width < 2:
            return
        b = self._box
        cross_set = set(cross_xs)
        up_set = set(up_xs)
        down_set = set(down_xs)
        chars = [b.h] * panel_width
        chars[0] = b.t_right
        chars[-1] = b.t_left
        for cx in cross_set:
            idx = cx - panel_x
            if 0 < idx < panel_width - 1:
                chars[idx] = b.cross
        for ux in up_set:
            idx = ux - panel_x
            if 0 < idx < panel_width - 1:
                chars[idx] = b.t_up
        for dx in down_set:
            idx = dx - panel_x
            if 0 < idx < panel_width - 1:
                chars[idx] = b.t_down
        self.put_str(y, panel_x, "".join(chars), role=role, max_width=panel_width)

    def draw_box(
        self,
        rect: Rect,
        *,
        role: ColorRole = ColorRole.BORDER,
        fill_interior: bool = False,
    ) -> None:
        """Draw a single-line rounded box within ``rect``."""
        if rect.height < 2 or rect.width < 2:
            return
        b = self._box
        inner_w = rect.width - 2
        top = b.tl + (b.h * inner_w) + b.tr
        bot = b.bl + (b.h * inner_w) + b.br
        self.put_str(rect.y, rect.x, top, role=role, max_width=rect.width)
        self.put_str(rect.bottom - 1, rect.x, bot, role=role, max_width=rect.width)
        for row in range(rect.y + 1, rect.bottom - 1):
            self.put_str(row, rect.x, b.v, role=role, max_width=1)
            self.put_str(row, rect.right - 1, b.v, role=role, max_width=1)
            if fill_interior and inner_w > 0:
                self.put_str(
                    row,
                    rect.x + 1,
                    " " * inner_w,
                    role=ColorRole.DEFAULT,
                    max_width=inner_w,
                )

    def draw_titled_box(
        self,
        rect: Rect,
        title: str,
        *,
        focused: bool = False,
        right_badge: str = "",
        border_role: ColorRole | None = None,
        fill_interior: bool = False,
    ) -> Rect:
        """Draw a btop-inspired rounded panel box with title and right badge; returns inner Rect."""
        frame_role = border_role or (ColorRole.BORDER_ACTIVE if focused else ColorRole.BORDER)
        title_role = ColorRole.TITLE_ACTIVE if focused else ColorRole.TITLE
        self.draw_box(rect, role=frame_role, fill_interior=fill_interior)

        if rect.width >= 6:
            title_text = f" {title} "
            max_title = max(0, rect.width - 4)
            clipped_title = self.clip(title_text, max_title)
            self.put_str(
                rect.y,
                rect.x + 2,
                clipped_title,
                role=title_role,
                max_width=max_title,
                bold=focused,
            )

            if right_badge:
                badge_text = f" {right_badge} "
                remaining = rect.width - 4 - len(clipped_title) - 1
                if remaining >= 4:
                    clipped_badge = self.clip(badge_text, remaining)
                    bx = rect.right - 2 - len(clipped_badge)
                    self.put_str(
                        rect.y,
                        bx,
                        clipped_badge,
                        role=ColorRole.MUTED if not focused else ColorRole.HEADER,
                        max_width=len(clipped_badge),
                    )
        return rect.inner(1, 1)
