"""Curses color pair management with automatic monochrome fallback."""

from __future__ import annotations

import curses
from enum import Enum, auto


class ColorRole(Enum):
    """Semantic color roles inspired by btop's high-contrast dashboard aesthetic."""

    DEFAULT = auto()
    BORDER = auto()
    BORDER_ACTIVE = auto()
    TITLE = auto()
    TITLE_ACTIVE = auto()
    HEADER = auto()
    SELECTED = auto()
    STAGED_INSERT = auto()
    STAGED_UPDATE = auto()
    STAGED_DELETE = auto()
    STATUS_BAR = auto()
    STATUS_CLEAN = auto()
    STATUS_STAGED = auto()
    STATUS_RO = auto()
    ERROR = auto()
    WARNING = auto()
    SUCCESS = auto()
    SQL_KEYWORD = auto()
    SQL_STRING = auto()
    MUTED = auto()
    MODAL_BORDER = auto()


class Theme:
    """Manages curses color pairs and degrades gracefully on monochrome terminals."""

    def __init__(self, *, monochrome: bool = False) -> None:
        self._monochrome = monochrome
        self._color_enabled = False
        self._attrs: dict[ColorRole, int] = {role: 0 for role in ColorRole}

    @property
    def color_enabled(self) -> bool:
        return self._color_enabled

    def init_curses(self) -> None:
        """Initialize curses colors if supported and not forced monochrome."""
        self._attrs = self._build_monochrome_attrs()
        if self._monochrome:
            self._color_enabled = False
            return

        try:
            if not curses.has_colors():
                self._color_enabled = False
                return
            curses.start_color()
            try:
                curses.use_default_colors()
                bg = -1
            except curses.error:
                bg = curses.COLOR_BLACK

            pair_defs: list[tuple[int, ColorRole, int, int, int]] = [
                (1, ColorRole.BORDER, curses.COLOR_BLUE, bg, 0),
                (2, ColorRole.BORDER_ACTIVE, curses.COLOR_CYAN, bg, curses.A_BOLD),
                (3, ColorRole.TITLE, curses.COLOR_WHITE, bg, curses.A_BOLD),
                (4, ColorRole.TITLE_ACTIVE, curses.COLOR_CYAN, bg, curses.A_BOLD),
                (5, ColorRole.HEADER, curses.COLOR_YELLOW, bg, curses.A_BOLD),
                (6, ColorRole.SELECTED, curses.COLOR_BLACK, curses.COLOR_CYAN, curses.A_BOLD),
                (7, ColorRole.STAGED_INSERT, curses.COLOR_GREEN, bg, curses.A_BOLD),
                (8, ColorRole.STAGED_UPDATE, curses.COLOR_YELLOW, bg, curses.A_BOLD),
                (9, ColorRole.STAGED_DELETE, curses.COLOR_RED, bg, curses.A_BOLD),
                (10, ColorRole.STATUS_BAR, curses.COLOR_WHITE, curses.COLOR_BLUE, 0),
                (11, ColorRole.STATUS_CLEAN, curses.COLOR_GREEN, bg, curses.A_BOLD),
                (12, ColorRole.STATUS_STAGED, curses.COLOR_YELLOW, bg, curses.A_BOLD),
                (13, ColorRole.STATUS_RO, curses.COLOR_MAGENTA, bg, curses.A_BOLD),
                (14, ColorRole.ERROR, curses.COLOR_RED, bg, curses.A_BOLD),
                (15, ColorRole.WARNING, curses.COLOR_YELLOW, bg, curses.A_BOLD),
                (16, ColorRole.SUCCESS, curses.COLOR_GREEN, bg, curses.A_BOLD),
                (17, ColorRole.SQL_KEYWORD, curses.COLOR_CYAN, bg, curses.A_BOLD),
                (18, ColorRole.SQL_STRING, curses.COLOR_GREEN, bg, 0),
                (19, ColorRole.MUTED, curses.COLOR_WHITE, bg, curses.A_DIM),
                (20, ColorRole.MODAL_BORDER, curses.COLOR_MAGENTA, bg, curses.A_BOLD),
            ]
            for pair_id, role, fg, pair_bg, extra in pair_defs:
                curses.init_pair(pair_id, fg, pair_bg)
                self._attrs[role] = curses.color_pair(pair_id) | extra
            self._attrs[ColorRole.DEFAULT] = 0
            self._color_enabled = True
        except curses.error:
            self._color_enabled = False
            self._attrs = self._build_monochrome_attrs()

    @staticmethod
    def _build_monochrome_attrs() -> dict[ColorRole, int]:
        return {
            ColorRole.DEFAULT: curses.A_NORMAL,
            ColorRole.BORDER: curses.A_DIM,
            ColorRole.BORDER_ACTIVE: curses.A_BOLD,
            ColorRole.TITLE: curses.A_NORMAL,
            ColorRole.TITLE_ACTIVE: curses.A_BOLD | curses.A_UNDERLINE,
            ColorRole.HEADER: curses.A_BOLD,
            ColorRole.SELECTED: curses.A_REVERSE,
            ColorRole.STAGED_INSERT: curses.A_BOLD,
            ColorRole.STAGED_UPDATE: curses.A_UNDERLINE | curses.A_BOLD,
            ColorRole.STAGED_DELETE: curses.A_REVERSE | curses.A_DIM,
            ColorRole.STATUS_BAR: curses.A_REVERSE,
            ColorRole.STATUS_CLEAN: curses.A_BOLD,
            ColorRole.STATUS_STAGED: curses.A_BOLD | curses.A_REVERSE,
            ColorRole.STATUS_RO: curses.A_BOLD,
            ColorRole.ERROR: curses.A_REVERSE | curses.A_BOLD,
            ColorRole.WARNING: curses.A_BOLD,
            ColorRole.SUCCESS: curses.A_BOLD,
            ColorRole.SQL_KEYWORD: curses.A_BOLD,
            ColorRole.SQL_STRING: curses.A_UNDERLINE,
            ColorRole.MUTED: curses.A_DIM,
            ColorRole.MODAL_BORDER: curses.A_BOLD,
        }

    def attr(
        self,
        role: ColorRole,
        *,
        bold: bool = False,
        reverse: bool = False,
        underline: bool = False,
        dim: bool = False,
    ) -> int:
        """Compute final curses attribute bitmask for a semantic role."""
        value = self._attrs.get(role, 0)
        if bold:
            value |= curses.A_BOLD
        if reverse:
            value |= curses.A_REVERSE
        if underline:
            value |= curses.A_UNDERLINE
        if dim:
            value |= curses.A_DIM
        return value
