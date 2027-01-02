"""Bounds-checked curses rendering layer with authentic btop separate rounded cards & border pills."""

from __future__ import annotations

import curses
import unicodedata
from collections.abc import Iterable, Sequence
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
class BorderPill:
    """A btop-style segmented pill embedded in a card's top (┐...┌) or bottom (┘...└) border."""

    hotkey: str
    label: str
    active: bool = True
    label_role: ColorRole | None = None
    hotkey_role: ColorRole | None = None

    @property
    def text_len(self) -> int:
        return len(self.hotkey) + len(self.label)


@dataclass(frozen=True)
class BoxChars:
    """Characters used for btop rounded cards, pill caps, dividers, and scrollbars."""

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
    # btop top-border pill caps: ┐label┌  and bottom-border pill caps: ┘label└
    top_pill_l: str
    top_pill_r: str
    bot_pill_l: str
    bot_pill_r: str
    scroll_thumb: str
    ellipsis: str
    pointer: str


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
    top_pill_l="┐",
    top_pill_r="┌",
    bot_pill_l="┘",
    bot_pill_r="└",
    scroll_thumb="┃",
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
    top_pill_l="]",
    top_pill_r="[",
    bot_pill_l="]",
    bot_pill_r="[",
    scroll_thumb="#",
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


_DISALLOWED_UNICODE_CATEGORIES = frozenset({"Cc", "Cf", "Cs", "Co", "Mn", "Me"})


def sanitize_single_line(text: str) -> str:
    """Strip control/BiDi/combining characters so untrusted DB values cannot spoof terminal UI."""
    cleaned = text.replace("\r\n", " ").replace("\n", " ").replace("\r", " ").replace("\t", "    ")
    out: list[str] = []
    for ch in cleaned:
        if ch.isprintable() and unicodedata.category(ch) not in _DISALLOWED_UNICODE_CATEGORIES:
            out.append(ch)
        else:
            out.append(" ")
    return "".join(out)


class SafeRenderer:
    """Safe, clipping-enforced drawing wrapper rendering authentic btop-style cards."""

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
        self.pill_hitboxes: list[tuple[int, int, int, str, str]] = []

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
        self.pill_hitboxes.clear()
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

    def _draw_pill_row(
        self,
        y: int,
        left_x: int,
        right_x: int,
        left_pills: Sequence[BorderPill],
        right_pills: Sequence[BorderPill],
        *,
        cap_l: str,
        cap_r: str,
        frame_role: ColorRole,
        focused: bool,
    ) -> None:
        """Render btop-style ┐hotkey label┌ or ┘hotkey label└ pills cleanly on a border line."""
        # Compute space reserved by right pills first so left & right never collide
        right_segments: list[tuple[BorderPill, int]] = []
        cursor_r = right_x
        for pill in reversed(right_pills):
            seg_w = pill.text_len + 2  # cap_l + content + cap_r
            if cursor_r - seg_w < left_x + 4:
                break
            cursor_r -= seg_w
            right_segments.append((pill, cursor_r))
            cursor_r -= 1  # single border dash between pills
        right_limit = cursor_r

        # Draw left pills
        cx = left_x
        for pill in left_pills:
            avail = right_limit - cx
            if avail < 4:
                break
            max_content = avail - 2
            hk = pill.hotkey[:max_content]
            rem = max_content - len(hk)
            lbl = self.clip(pill.label, rem) if rem > 0 else ""

            seg_start = cx
            self.put_str(y, cx, cap_l, role=frame_role, max_width=1)
            cx += 1
            if hk:
                hk_role = pill.hotkey_role or ColorRole.HOTKEY
                self.put_str(y, cx, hk, role=hk_role, max_width=len(hk), bold=True)
                cx += len(hk)
            if lbl:
                lbl_role = pill.label_role or (
                    ColorRole.TITLE_ACTIVE
                    if (pill.active and focused)
                    else (ColorRole.TITLE if pill.active else ColorRole.MUTED)
                )
                self.put_str(
                    y,
                    cx,
                    lbl,
                    role=lbl_role,
                    max_width=len(lbl),
                    bold=pill.active,
                )
                cx += len(lbl)
            self.put_str(y, cx, cap_r, role=frame_role, max_width=1)
            self.pill_hitboxes.append((y, seg_start, cx, pill.hotkey, pill.label))
            cx += 2  # leave 1 border line char between pills

        # Draw right pills
        for pill, rx in right_segments:
            self.put_str(y, rx, cap_l, role=frame_role, max_width=1)
            pos = rx + 1
            if pill.hotkey:
                hk_role = pill.hotkey_role or ColorRole.HOTKEY
                self.put_str(y, pos, pill.hotkey, role=hk_role, max_width=len(pill.hotkey), bold=True)
                pos += len(pill.hotkey)
            if pill.label:
                lbl_role = pill.label_role or (ColorRole.TITLE if pill.active else ColorRole.MUTED)
                self.put_str(
                    y,
                    pos,
                    pill.label,
                    role=lbl_role,
                    max_width=len(pill.label),
                    bold=pill.active and focused,
                )
                pos += len(pill.label)
            self.put_str(y, pos, cap_r, role=frame_role, max_width=1)
            self.pill_hitboxes.append((y, rx, pos, pill.hotkey, pill.label))

    def draw_btop_card(
        self,
        rect: Rect,
        *,
        top_left: Sequence[BorderPill] = (),
        top_right: Sequence[BorderPill] = (),
        bottom_left: Sequence[BorderPill] = (),
        bottom_right: Sequence[BorderPill] = (),
        focused: bool = False,
        border_role: ColorRole = ColorRole.BORDER,
        fill_interior: bool = False,
    ) -> Rect:
        """Draw an independent btop rounded card with top (┐...┌) and bottom (┘...└) pills."""
        frame_role = ColorRole.BORDER_ACTIVE if focused else border_role
        self.draw_box(rect, role=frame_role, fill_interior=fill_interior)
        if rect.width >= 6:
            b = self._box
            if top_left or top_right:
                self._draw_pill_row(
                    rect.y,
                    rect.x + 2,
                    rect.right - 2,
                    top_left,
                    top_right,
                    cap_l=b.top_pill_l,
                    cap_r=b.top_pill_r,
                    frame_role=frame_role,
                    focused=focused,
                )
            if (bottom_left or bottom_right) and rect.height >= 3:
                self._draw_pill_row(
                    rect.bottom - 1,
                    rect.x + 2,
                    rect.right - 2,
                    bottom_left,
                    bottom_right,
                    cap_l=b.bot_pill_l,
                    cap_r=b.bot_pill_r,
                    frame_role=frame_role,
                    focused=focused,
                )
        return rect.inner(1, 1)

    def draw_scrollbar(
        self,
        rect: Rect,
        *,
        scroll: int,
        visible: int,
        total: int,
        role: ColorRole = ColorRole.BORDER,
        thumb_role: ColorRole = ColorRole.HOTKEY,
    ) -> None:
        """Draw a btop-style vertical scrollbar embedded along a card's right border."""
        track_h = rect.height - 2
        if track_h < 3 or total <= visible or visible <= 0:
            return
        x = rect.right - 1
        top_y = rect.y + 1
        max_scroll = max(1, total - visible)
        thumb_h = max(1, int(round((visible / total) * track_h)))
        thumb_h = min(thumb_h, track_h)
        thumb_pos = int(round((min(scroll, max_scroll) / max_scroll) * (track_h - thumb_h)))
        for offset in range(track_h):
            if thumb_pos <= offset < thumb_pos + thumb_h:
                self.put_str(top_y + offset, x, self._box.scroll_thumb, role=thumb_role, max_width=1)
            else:
                self.put_str(top_y + offset, x, self._box.v, role=role, max_width=1)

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
        """Compatibility helper drawing a btop-style titled rounded card (used by modals & tests)."""
        tl = (BorderPill(hotkey="", label=title, active=True),) if title else ()
        tr = (BorderPill(hotkey="", label=right_badge, active=False),) if right_badge else ()
        return self.draw_btop_card(
            rect,
            top_left=tl,
            top_right=tr,
            focused=focused,
            border_role=border_role or ColorRole.BORDER,
            fill_interior=fill_interior,
        )
