"""Curses theme catalog (12 built-in themes) with 256-color, 8-color, and monochrome fallbacks."""

from __future__ import annotations

import curses
from dataclasses import dataclass
from enum import Enum, auto


class ColorRole(Enum):
    """Semantic color roles for Tabula's btop-inspired dashboard UI."""

    DEFAULT = auto()
    BORDER = auto()
    BORDER_ACTIVE = auto()
    TITLE = auto()
    TITLE_ACTIVE = auto()
    HEADER = auto()
    SELECTED = auto()
    ROW_SELECTED = auto()
    ROW_SELECTED_DIM = auto()
    TEXT_SELECTION = auto()
    SEARCH_MATCH = auto()
    BRACKET_MATCH = auto()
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
    SQL_NUMBER = auto()
    MUTED = auto()
    MODAL_BORDER = auto()
    POPUP_BG = auto()
    POPUP_SELECTED = auto()


# (fg_256, bg_256, fg_8, bg_8, extra_attr)
# Background -1 means terminal default background.
ColorSpec = tuple[int, int, int, int, int]


@dataclass(frozen=True)
class ThemePalette:
    """Declarative palette supporting both 256-color and 8-color terminals."""

    key: str
    name: str
    description: str
    roles: dict[ColorRole, ColorSpec]


def _make_palette(
    key: str,
    name: str,
    description: str,
    *,
    border: ColorSpec,
    border_active: ColorSpec,
    title: ColorSpec,
    title_active: ColorSpec,
    header: ColorSpec,
    selected: ColorSpec,
    row_selected: ColorSpec,
    row_selected_dim: ColorSpec,
    text_selection: ColorSpec,
    search_match: ColorSpec,
    bracket_match: ColorSpec,
    staged_insert: ColorSpec,
    staged_update: ColorSpec,
    staged_delete: ColorSpec,
    status_bar: ColorSpec,
    status_clean: ColorSpec,
    status_staged: ColorSpec,
    status_ro: ColorSpec,
    error: ColorSpec,
    warning: ColorSpec,
    success: ColorSpec,
    sql_keyword: ColorSpec,
    sql_string: ColorSpec,
    sql_number: ColorSpec,
    muted: ColorSpec,
    modal_border: ColorSpec,
    popup_bg: ColorSpec,
    popup_selected: ColorSpec,
) -> ThemePalette:
    return ThemePalette(
        key=key,
        name=name,
        description=description,
        roles={
            ColorRole.BORDER: border,
            ColorRole.BORDER_ACTIVE: border_active,
            ColorRole.TITLE: title,
            ColorRole.TITLE_ACTIVE: title_active,
            ColorRole.HEADER: header,
            ColorRole.SELECTED: selected,
            ColorRole.ROW_SELECTED: row_selected,
            ColorRole.ROW_SELECTED_DIM: row_selected_dim,
            ColorRole.TEXT_SELECTION: text_selection,
            ColorRole.SEARCH_MATCH: search_match,
            ColorRole.BRACKET_MATCH: bracket_match,
            ColorRole.STAGED_INSERT: staged_insert,
            ColorRole.STAGED_UPDATE: staged_update,
            ColorRole.STAGED_DELETE: staged_delete,
            ColorRole.STATUS_BAR: status_bar,
            ColorRole.STATUS_CLEAN: status_clean,
            ColorRole.STATUS_STAGED: status_staged,
            ColorRole.STATUS_RO: status_ro,
            ColorRole.ERROR: error,
            ColorRole.WARNING: warning,
            ColorRole.SUCCESS: success,
            ColorRole.SQL_KEYWORD: sql_keyword,
            ColorRole.SQL_STRING: sql_string,
            ColorRole.SQL_NUMBER: sql_number,
            ColorRole.MUTED: muted,
            ColorRole.MODAL_BORDER: modal_border,
            ColorRole.POPUP_BG: popup_bg,
            ColorRole.POPUP_SELECTED: popup_selected,
        },
    )


_B = curses.A_BOLD
_D = curses.A_DIM
_U = curses.A_UNDERLINE
_R = curses.A_REVERSE

THEMES: dict[str, ThemePalette] = {
    "btop_dark": _make_palette(
        "btop_dark",
        "btop Dark",
        "Classic btop-inspired cobalt & cyan dashboard",
        border=(60, -1, curses.COLOR_BLUE, -1, 0),
        border_active=(51, -1, curses.COLOR_CYAN, -1, _B),
        title=(252, -1, curses.COLOR_WHITE, -1, _B),
        title_active=(51, -1, curses.COLOR_CYAN, -1, _B),
        header=(221, -1, curses.COLOR_YELLOW, -1, _B),
        selected=(16, 51, curses.COLOR_BLACK, curses.COLOR_CYAN, _B),
        row_selected=(255, 24, curses.COLOR_WHITE, curses.COLOR_BLUE, 0),
        row_selected_dim=(252, 236, curses.COLOR_WHITE, curses.COLOR_BLACK, _B),
        text_selection=(16, 117, curses.COLOR_BLACK, curses.COLOR_CYAN, 0),
        search_match=(16, 220, curses.COLOR_BLACK, curses.COLOR_YELLOW, _B),
        bracket_match=(226, 24, curses.COLOR_YELLOW, curses.COLOR_BLUE, _B),
        staged_insert=(82, -1, curses.COLOR_GREEN, -1, _B),
        staged_update=(220, -1, curses.COLOR_YELLOW, -1, _B),
        staged_delete=(203, -1, curses.COLOR_RED, -1, _B),
        status_bar=(255, 24, curses.COLOR_WHITE, curses.COLOR_BLUE, 0),
        status_clean=(84, -1, curses.COLOR_GREEN, -1, _B),
        status_staged=(220, -1, curses.COLOR_YELLOW, -1, _B),
        status_ro=(213, -1, curses.COLOR_MAGENTA, -1, _B),
        error=(203, -1, curses.COLOR_RED, -1, _B),
        warning=(220, -1, curses.COLOR_YELLOW, -1, _B),
        success=(84, -1, curses.COLOR_GREEN, -1, _B),
        sql_keyword=(81, -1, curses.COLOR_CYAN, -1, _B),
        sql_string=(114, -1, curses.COLOR_GREEN, -1, 0),
        sql_number=(215, -1, curses.COLOR_MAGENTA, -1, 0),
        muted=(244, -1, curses.COLOR_WHITE, -1, _D),
        modal_border=(177, -1, curses.COLOR_MAGENTA, -1, _B),
        popup_bg=(253, 236, curses.COLOR_WHITE, curses.COLOR_BLACK, 0),
        popup_selected=(16, 81, curses.COLOR_BLACK, curses.COLOR_CYAN, _B),
    ),
    "dracula": _make_palette(
        "dracula",
        "Dracula",
        "Vibrant purple, pink & neon green dark theme",
        border=(61, -1, curses.COLOR_MAGENTA, -1, 0),
        border_active=(141, -1, curses.COLOR_MAGENTA, -1, _B),
        title=(255, -1, curses.COLOR_WHITE, -1, _B),
        title_active=(212, -1, curses.COLOR_MAGENTA, -1, _B),
        header=(228, -1, curses.COLOR_YELLOW, -1, _B),
        selected=(16, 141, curses.COLOR_BLACK, curses.COLOR_MAGENTA, _B),
        row_selected=(255, 238, curses.COLOR_WHITE, curses.COLOR_BLUE, 0),
        row_selected_dim=(251, 236, curses.COLOR_WHITE, curses.COLOR_BLACK, _B),
        text_selection=(16, 212, curses.COLOR_BLACK, curses.COLOR_MAGENTA, 0),
        search_match=(16, 228, curses.COLOR_BLACK, curses.COLOR_YELLOW, _B),
        bracket_match=(84, 238, curses.COLOR_GREEN, curses.COLOR_BLACK, _B),
        staged_insert=(84, -1, curses.COLOR_GREEN, -1, _B),
        staged_update=(215, -1, curses.COLOR_YELLOW, -1, _B),
        staged_delete=(203, -1, curses.COLOR_RED, -1, _B),
        status_bar=(255, 61, curses.COLOR_WHITE, curses.COLOR_MAGENTA, 0),
        status_clean=(84, -1, curses.COLOR_GREEN, -1, _B),
        status_staged=(228, -1, curses.COLOR_YELLOW, -1, _B),
        status_ro=(212, -1, curses.COLOR_MAGENTA, -1, _B),
        error=(203, -1, curses.COLOR_RED, -1, _B),
        warning=(215, -1, curses.COLOR_YELLOW, -1, _B),
        success=(84, -1, curses.COLOR_GREEN, -1, _B),
        sql_keyword=(212, -1, curses.COLOR_MAGENTA, -1, _B),
        sql_string=(228, -1, curses.COLOR_YELLOW, -1, 0),
        sql_number=(141, -1, curses.COLOR_CYAN, -1, 0),
        muted=(103, -1, curses.COLOR_WHITE, -1, _D),
        modal_border=(117, -1, curses.COLOR_CYAN, -1, _B),
        popup_bg=(255, 237, curses.COLOR_WHITE, curses.COLOR_BLACK, 0),
        popup_selected=(16, 212, curses.COLOR_BLACK, curses.COLOR_MAGENTA, _B),
    ),
    "nord": _make_palette(
        "nord",
        "Nord",
        "Arctic frost blues, snow whites & aurora accents",
        border=(67, -1, curses.COLOR_BLUE, -1, 0),
        border_active=(110, -1, curses.COLOR_CYAN, -1, _B),
        title=(254, -1, curses.COLOR_WHITE, -1, _B),
        title_active=(116, -1, curses.COLOR_CYAN, -1, _B),
        header=(222, -1, curses.COLOR_YELLOW, -1, _B),
        selected=(16, 110, curses.COLOR_BLACK, curses.COLOR_CYAN, _B),
        row_selected=(255, 24, curses.COLOR_WHITE, curses.COLOR_BLUE, 0),
        row_selected_dim=(252, 237, curses.COLOR_WHITE, curses.COLOR_BLACK, _B),
        text_selection=(16, 116, curses.COLOR_BLACK, curses.COLOR_CYAN, 0),
        search_match=(16, 222, curses.COLOR_BLACK, curses.COLOR_YELLOW, _B),
        bracket_match=(116, 24, curses.COLOR_CYAN, curses.COLOR_BLUE, _B),
        staged_insert=(108, -1, curses.COLOR_GREEN, -1, _B),
        staged_update=(222, -1, curses.COLOR_YELLOW, -1, _B),
        staged_delete=(167, -1, curses.COLOR_RED, -1, _B),
        status_bar=(254, 60, curses.COLOR_WHITE, curses.COLOR_BLUE, 0),
        status_clean=(108, -1, curses.COLOR_GREEN, -1, _B),
        status_staged=(222, -1, curses.COLOR_YELLOW, -1, _B),
        status_ro=(139, -1, curses.COLOR_MAGENTA, -1, _B),
        error=(167, -1, curses.COLOR_RED, -1, _B),
        warning=(222, -1, curses.COLOR_YELLOW, -1, _B),
        success=(108, -1, curses.COLOR_GREEN, -1, _B),
        sql_keyword=(110, -1, curses.COLOR_CYAN, -1, _B),
        sql_string=(108, -1, curses.COLOR_GREEN, -1, 0),
        sql_number=(139, -1, curses.COLOR_MAGENTA, -1, 0),
        muted=(103, -1, curses.COLOR_WHITE, -1, _D),
        modal_border=(116, -1, curses.COLOR_CYAN, -1, _B),
        popup_bg=(254, 237, curses.COLOR_WHITE, curses.COLOR_BLACK, 0),
        popup_selected=(16, 116, curses.COLOR_BLACK, curses.COLOR_CYAN, _B),
    ),
    "gruvbox": _make_palette(
        "gruvbox",
        "Gruvbox Dark",
        "Warm retro amber, olive green & terracotta palette",
        border=(137, -1, curses.COLOR_YELLOW, -1, _D),
        border_active=(214, -1, curses.COLOR_YELLOW, -1, _B),
        title=(223, -1, curses.COLOR_WHITE, -1, _B),
        title_active=(214, -1, curses.COLOR_YELLOW, -1, _B),
        header=(214, -1, curses.COLOR_YELLOW, -1, _B),
        selected=(16, 214, curses.COLOR_BLACK, curses.COLOR_YELLOW, _B),
        row_selected=(223, 237, curses.COLOR_WHITE, curses.COLOR_RED, 0),
        row_selected_dim=(223, 236, curses.COLOR_WHITE, curses.COLOR_BLACK, _B),
        text_selection=(16, 208, curses.COLOR_BLACK, curses.COLOR_YELLOW, 0),
        search_match=(16, 226, curses.COLOR_BLACK, curses.COLOR_YELLOW, _B),
        bracket_match=(214, 237, curses.COLOR_YELLOW, curses.COLOR_BLACK, _B),
        staged_insert=(142, -1, curses.COLOR_GREEN, -1, _B),
        staged_update=(214, -1, curses.COLOR_YELLOW, -1, _B),
        staged_delete=(167, -1, curses.COLOR_RED, -1, _B),
        status_bar=(223, 94, curses.COLOR_WHITE, curses.COLOR_YELLOW, _B),
        status_clean=(142, -1, curses.COLOR_GREEN, -1, _B),
        status_staged=(214, -1, curses.COLOR_YELLOW, -1, _B),
        status_ro=(175, -1, curses.COLOR_MAGENTA, -1, _B),
        error=(167, -1, curses.COLOR_RED, -1, _B),
        warning=(214, -1, curses.COLOR_YELLOW, -1, _B),
        success=(142, -1, curses.COLOR_GREEN, -1, _B),
        sql_keyword=(167, -1, curses.COLOR_RED, -1, _B),
        sql_string=(142, -1, curses.COLOR_GREEN, -1, 0),
        sql_number=(175, -1, curses.COLOR_MAGENTA, -1, 0),
        muted=(245, -1, curses.COLOR_WHITE, -1, _D),
        modal_border=(208, -1, curses.COLOR_YELLOW, -1, _B),
        popup_bg=(223, 236, curses.COLOR_WHITE, curses.COLOR_BLACK, 0),
        popup_selected=(16, 214, curses.COLOR_BLACK, curses.COLOR_YELLOW, _B),
    ),
    "monokai": _make_palette(
        "monokai",
        "Monokai Pro",
        "High-contrast neon pink, electric lime & sunny yellow",
        border=(242, -1, curses.COLOR_WHITE, -1, _D),
        border_active=(197, -1, curses.COLOR_MAGENTA, -1, _B),
        title=(255, -1, curses.COLOR_WHITE, -1, _B),
        title_active=(197, -1, curses.COLOR_MAGENTA, -1, _B),
        header=(227, -1, curses.COLOR_YELLOW, -1, _B),
        selected=(16, 148, curses.COLOR_BLACK, curses.COLOR_GREEN, _B),
        row_selected=(255, 238, curses.COLOR_WHITE, curses.COLOR_MAGENTA, 0),
        row_selected_dim=(252, 236, curses.COLOR_WHITE, curses.COLOR_BLACK, _B),
        text_selection=(16, 197, curses.COLOR_BLACK, curses.COLOR_MAGENTA, 0),
        search_match=(16, 227, curses.COLOR_BLACK, curses.COLOR_YELLOW, _B),
        bracket_match=(81, 238, curses.COLOR_CYAN, curses.COLOR_BLACK, _B),
        staged_insert=(148, -1, curses.COLOR_GREEN, -1, _B),
        staged_update=(208, -1, curses.COLOR_YELLOW, -1, _B),
        staged_delete=(197, -1, curses.COLOR_RED, -1, _B),
        status_bar=(255, 237, curses.COLOR_WHITE, curses.COLOR_MAGENTA, 0),
        status_clean=(148, -1, curses.COLOR_GREEN, -1, _B),
        status_staged=(227, -1, curses.COLOR_YELLOW, -1, _B),
        status_ro=(141, -1, curses.COLOR_MAGENTA, -1, _B),
        error=(197, -1, curses.COLOR_RED, -1, _B),
        warning=(208, -1, curses.COLOR_YELLOW, -1, _B),
        success=(148, -1, curses.COLOR_GREEN, -1, _B),
        sql_keyword=(197, -1, curses.COLOR_MAGENTA, -1, _B),
        sql_string=(227, -1, curses.COLOR_YELLOW, -1, 0),
        sql_number=(141, -1, curses.COLOR_CYAN, -1, 0),
        muted=(243, -1, curses.COLOR_WHITE, -1, _D),
        modal_border=(81, -1, curses.COLOR_CYAN, -1, _B),
        popup_bg=(255, 236, curses.COLOR_WHITE, curses.COLOR_BLACK, 0),
        popup_selected=(16, 148, curses.COLOR_BLACK, curses.COLOR_GREEN, _B),
    ),
    "tokyo_night": _make_palette(
        "tokyo_night",
        "Tokyo Night",
        "Deep midnight indigo, electric blue & neon violet",
        border=(60, -1, curses.COLOR_BLUE, -1, 0),
        border_active=(111, -1, curses.COLOR_BLUE, -1, _B),
        title=(254, -1, curses.COLOR_WHITE, -1, _B),
        title_active=(141, -1, curses.COLOR_MAGENTA, -1, _B),
        header=(117, -1, curses.COLOR_CYAN, -1, _B),
        selected=(16, 111, curses.COLOR_BLACK, curses.COLOR_CYAN, _B),
        row_selected=(255, 18, curses.COLOR_WHITE, curses.COLOR_BLUE, 0),
        row_selected_dim=(252, 236, curses.COLOR_WHITE, curses.COLOR_BLACK, _B),
        text_selection=(16, 141, curses.COLOR_BLACK, curses.COLOR_MAGENTA, 0),
        search_match=(16, 222, curses.COLOR_BLACK, curses.COLOR_YELLOW, _B),
        bracket_match=(117, 18, curses.COLOR_CYAN, curses.COLOR_BLUE, _B),
        staged_insert=(114, -1, curses.COLOR_GREEN, -1, _B),
        staged_update=(222, -1, curses.COLOR_YELLOW, -1, _B),
        staged_delete=(204, -1, curses.COLOR_RED, -1, _B),
        status_bar=(255, 18, curses.COLOR_WHITE, curses.COLOR_BLUE, 0),
        status_clean=(114, -1, curses.COLOR_GREEN, -1, _B),
        status_staged=(222, -1, curses.COLOR_YELLOW, -1, _B),
        status_ro=(141, -1, curses.COLOR_MAGENTA, -1, _B),
        error=(204, -1, curses.COLOR_RED, -1, _B),
        warning=(222, -1, curses.COLOR_YELLOW, -1, _B),
        success=(114, -1, curses.COLOR_GREEN, -1, _B),
        sql_keyword=(141, -1, curses.COLOR_MAGENTA, -1, _B),
        sql_string=(114, -1, curses.COLOR_GREEN, -1, 0),
        sql_number=(215, -1, curses.COLOR_YELLOW, -1, 0),
        muted=(60, -1, curses.COLOR_WHITE, -1, _D),
        modal_border=(141, -1, curses.COLOR_MAGENTA, -1, _B),
        popup_bg=(254, 17, curses.COLOR_WHITE, curses.COLOR_BLUE, 0),
        popup_selected=(16, 111, curses.COLOR_BLACK, curses.COLOR_CYAN, _B),
    ),
    "catppuccin": _make_palette(
        "catppuccin",
        "Catppuccin Mocha",
        "Soothing pastel lavender, peach, mint & flamingo",
        border=(103, -1, curses.COLOR_MAGENTA, -1, _D),
        border_active=(183, -1, curses.COLOR_MAGENTA, -1, _B),
        title=(254, -1, curses.COLOR_WHITE, -1, _B),
        title_active=(183, -1, curses.COLOR_MAGENTA, -1, _B),
        header=(216, -1, curses.COLOR_YELLOW, -1, _B),
        selected=(16, 183, curses.COLOR_BLACK, curses.COLOR_MAGENTA, _B),
        row_selected=(255, 238, curses.COLOR_WHITE, curses.COLOR_BLUE, 0),
        row_selected_dim=(252, 236, curses.COLOR_WHITE, curses.COLOR_BLACK, _B),
        text_selection=(16, 153, curses.COLOR_BLACK, curses.COLOR_CYAN, 0),
        search_match=(16, 223, curses.COLOR_BLACK, curses.COLOR_YELLOW, _B),
        bracket_match=(216, 238, curses.COLOR_YELLOW, curses.COLOR_BLACK, _B),
        staged_insert=(151, -1, curses.COLOR_GREEN, -1, _B),
        staged_update=(223, -1, curses.COLOR_YELLOW, -1, _B),
        staged_delete=(211, -1, curses.COLOR_RED, -1, _B),
        status_bar=(16, 183, curses.COLOR_BLACK, curses.COLOR_MAGENTA, _B),
        status_clean=(151, -1, curses.COLOR_GREEN, -1, _B),
        status_staged=(223, -1, curses.COLOR_YELLOW, -1, _B),
        status_ro=(218, -1, curses.COLOR_MAGENTA, -1, _B),
        error=(211, -1, curses.COLOR_RED, -1, _B),
        warning=(216, -1, curses.COLOR_YELLOW, -1, _B),
        success=(151, -1, curses.COLOR_GREEN, -1, _B),
        sql_keyword=(183, -1, curses.COLOR_MAGENTA, -1, _B),
        sql_string=(151, -1, curses.COLOR_GREEN, -1, 0),
        sql_number=(216, -1, curses.COLOR_YELLOW, -1, 0),
        muted=(103, -1, curses.COLOR_WHITE, -1, _D),
        modal_border=(153, -1, curses.COLOR_CYAN, -1, _B),
        popup_bg=(254, 237, curses.COLOR_WHITE, curses.COLOR_BLACK, 0),
        popup_selected=(16, 183, curses.COLOR_BLACK, curses.COLOR_MAGENTA, _B),
    ),
    "solarized_dark": _make_palette(
        "solarized_dark",
        "Solarized Dark",
        "Precision teal, warm gold & balanced slate tones",
        border=(66, -1, curses.COLOR_CYAN, -1, _D),
        border_active=(37, -1, curses.COLOR_CYAN, -1, _B),
        title=(250, -1, curses.COLOR_WHITE, -1, _B),
        title_active=(37, -1, curses.COLOR_CYAN, -1, _B),
        header=(136, -1, curses.COLOR_YELLOW, -1, _B),
        selected=(16, 37, curses.COLOR_BLACK, curses.COLOR_CYAN, _B),
        row_selected=(254, 23, curses.COLOR_WHITE, curses.COLOR_CYAN, 0),
        row_selected_dim=(250, 236, curses.COLOR_WHITE, curses.COLOR_BLACK, _B),
        text_selection=(16, 136, curses.COLOR_BLACK, curses.COLOR_YELLOW, 0),
        search_match=(16, 178, curses.COLOR_BLACK, curses.COLOR_YELLOW, _B),
        bracket_match=(136, 23, curses.COLOR_YELLOW, curses.COLOR_BLACK, _B),
        staged_insert=(64, -1, curses.COLOR_GREEN, -1, _B),
        staged_update=(136, -1, curses.COLOR_YELLOW, -1, _B),
        staged_delete=(160, -1, curses.COLOR_RED, -1, _B),
        status_bar=(254, 23, curses.COLOR_WHITE, curses.COLOR_CYAN, 0),
        status_clean=(64, -1, curses.COLOR_GREEN, -1, _B),
        status_staged=(136, -1, curses.COLOR_YELLOW, -1, _B),
        status_ro=(125, -1, curses.COLOR_MAGENTA, -1, _B),
        error=(160, -1, curses.COLOR_RED, -1, _B),
        warning=(166, -1, curses.COLOR_YELLOW, -1, _B),
        success=(64, -1, curses.COLOR_GREEN, -1, _B),
        sql_keyword=(33, -1, curses.COLOR_BLUE, -1, _B),
        sql_string=(37, -1, curses.COLOR_CYAN, -1, 0),
        sql_number=(166, -1, curses.COLOR_YELLOW, -1, 0),
        muted=(242, -1, curses.COLOR_WHITE, -1, _D),
        modal_border=(136, -1, curses.COLOR_YELLOW, -1, _B),
        popup_bg=(254, 23, curses.COLOR_WHITE, curses.COLOR_BLACK, 0),
        popup_selected=(16, 37, curses.COLOR_BLACK, curses.COLOR_CYAN, _B),
    ),
    "one_dark": _make_palette(
        "one_dark",
        "One Dark",
        "Classic editor sky blue, orchid purple & soft gold",
        border=(240, -1, curses.COLOR_BLUE, -1, _D),
        border_active=(75, -1, curses.COLOR_CYAN, -1, _B),
        title=(253, -1, curses.COLOR_WHITE, -1, _B),
        title_active=(75, -1, curses.COLOR_CYAN, -1, _B),
        header=(180, -1, curses.COLOR_YELLOW, -1, _B),
        selected=(16, 75, curses.COLOR_BLACK, curses.COLOR_CYAN, _B),
        row_selected=(255, 238, curses.COLOR_WHITE, curses.COLOR_BLUE, 0),
        row_selected_dim=(252, 236, curses.COLOR_WHITE, curses.COLOR_BLACK, _B),
        text_selection=(16, 176, curses.COLOR_BLACK, curses.COLOR_MAGENTA, 0),
        search_match=(16, 180, curses.COLOR_BLACK, curses.COLOR_YELLOW, _B),
        bracket_match=(75, 238, curses.COLOR_CYAN, curses.COLOR_BLACK, _B),
        staged_insert=(114, -1, curses.COLOR_GREEN, -1, _B),
        staged_update=(180, -1, curses.COLOR_YELLOW, -1, _B),
        staged_delete=(204, -1, curses.COLOR_RED, -1, _B),
        status_bar=(255, 24, curses.COLOR_WHITE, curses.COLOR_BLUE, 0),
        status_clean=(114, -1, curses.COLOR_GREEN, -1, _B),
        status_staged=(180, -1, curses.COLOR_YELLOW, -1, _B),
        status_ro=(176, -1, curses.COLOR_MAGENTA, -1, _B),
        error=(204, -1, curses.COLOR_RED, -1, _B),
        warning=(180, -1, curses.COLOR_YELLOW, -1, _B),
        success=(114, -1, curses.COLOR_GREEN, -1, _B),
        sql_keyword=(176, -1, curses.COLOR_MAGENTA, -1, _B),
        sql_string=(114, -1, curses.COLOR_GREEN, -1, 0),
        sql_number=(173, -1, curses.COLOR_YELLOW, -1, 0),
        muted=(244, -1, curses.COLOR_WHITE, -1, _D),
        modal_border=(176, -1, curses.COLOR_MAGENTA, -1, _B),
        popup_bg=(253, 237, curses.COLOR_WHITE, curses.COLOR_BLACK, 0),
        popup_selected=(16, 75, curses.COLOR_BLACK, curses.COLOR_CYAN, _B),
    ),
    "matrix": _make_palette(
        "matrix",
        "Matrix Terminal",
        "Phosphor green mainframe aesthetic with emerald rows",
        border=(28, -1, curses.COLOR_GREEN, -1, _D),
        border_active=(46, -1, curses.COLOR_GREEN, -1, _B),
        title=(40, -1, curses.COLOR_GREEN, -1, _B),
        title_active=(82, -1, curses.COLOR_GREEN, -1, _B),
        header=(118, -1, curses.COLOR_GREEN, -1, _B),
        selected=(16, 46, curses.COLOR_BLACK, curses.COLOR_GREEN, _B),
        row_selected=(154, 22, curses.COLOR_WHITE, curses.COLOR_GREEN, 0),
        row_selected_dim=(77, 235, curses.COLOR_GREEN, curses.COLOR_BLACK, _B),
        text_selection=(16, 82, curses.COLOR_BLACK, curses.COLOR_GREEN, 0),
        search_match=(16, 190, curses.COLOR_BLACK, curses.COLOR_YELLOW, _B),
        bracket_match=(226, 22, curses.COLOR_YELLOW, curses.COLOR_GREEN, _B),
        staged_insert=(46, -1, curses.COLOR_GREEN, -1, _B),
        staged_update=(226, -1, curses.COLOR_YELLOW, -1, _B),
        staged_delete=(196, -1, curses.COLOR_RED, -1, _B),
        status_bar=(16, 40, curses.COLOR_BLACK, curses.COLOR_GREEN, _B),
        status_clean=(46, -1, curses.COLOR_GREEN, -1, _B),
        status_staged=(226, -1, curses.COLOR_YELLOW, -1, _B),
        status_ro=(154, -1, curses.COLOR_CYAN, -1, _B),
        error=(196, -1, curses.COLOR_RED, -1, _B),
        warning=(226, -1, curses.COLOR_YELLOW, -1, _B),
        success=(46, -1, curses.COLOR_GREEN, -1, _B),
        sql_keyword=(82, -1, curses.COLOR_GREEN, -1, _B),
        sql_string=(156, -1, curses.COLOR_CYAN, -1, 0),
        sql_number=(190, -1, curses.COLOR_YELLOW, -1, 0),
        muted=(28, -1, curses.COLOR_GREEN, -1, _D),
        modal_border=(82, -1, curses.COLOR_GREEN, -1, _B),
        popup_bg=(82, 22, curses.COLOR_GREEN, curses.COLOR_BLACK, 0),
        popup_selected=(16, 46, curses.COLOR_BLACK, curses.COLOR_GREEN, _B),
    ),
    "cyberpunk": _make_palette(
        "cyberpunk",
        "Cyberpunk Neon",
        "Electric magenta, laser cyan & blazing gold contrast",
        border=(90, -1, curses.COLOR_MAGENTA, -1, 0),
        border_active=(201, -1, curses.COLOR_MAGENTA, -1, _B),
        title=(51, -1, curses.COLOR_CYAN, -1, _B),
        title_active=(226, -1, curses.COLOR_YELLOW, -1, _B),
        header=(226, -1, curses.COLOR_YELLOW, -1, _B),
        selected=(16, 201, curses.COLOR_BLACK, curses.COLOR_MAGENTA, _B),
        row_selected=(255, 53, curses.COLOR_WHITE, curses.COLOR_MAGENTA, 0),
        row_selected_dim=(252, 236, curses.COLOR_WHITE, curses.COLOR_BLACK, _B),
        text_selection=(16, 51, curses.COLOR_BLACK, curses.COLOR_CYAN, 0),
        search_match=(16, 226, curses.COLOR_BLACK, curses.COLOR_YELLOW, _B),
        bracket_match=(51, 53, curses.COLOR_CYAN, curses.COLOR_MAGENTA, _B),
        staged_insert=(48, -1, curses.COLOR_GREEN, -1, _B),
        staged_update=(226, -1, curses.COLOR_YELLOW, -1, _B),
        staged_delete=(197, -1, curses.COLOR_RED, -1, _B),
        status_bar=(16, 51, curses.COLOR_BLACK, curses.COLOR_CYAN, _B),
        status_clean=(48, -1, curses.COLOR_GREEN, -1, _B),
        status_staged=(226, -1, curses.COLOR_YELLOW, -1, _B),
        status_ro=(201, -1, curses.COLOR_MAGENTA, -1, _B),
        error=(197, -1, curses.COLOR_RED, -1, _B),
        warning=(226, -1, curses.COLOR_YELLOW, -1, _B),
        success=(48, -1, curses.COLOR_GREEN, -1, _B),
        sql_keyword=(201, -1, curses.COLOR_MAGENTA, -1, _B),
        sql_string=(51, -1, curses.COLOR_CYAN, -1, 0),
        sql_number=(226, -1, curses.COLOR_YELLOW, -1, 0),
        muted=(132, -1, curses.COLOR_MAGENTA, -1, _D),
        modal_border=(51, -1, curses.COLOR_CYAN, -1, _B),
        popup_bg=(255, 53, curses.COLOR_WHITE, curses.COLOR_MAGENTA, 0),
        popup_selected=(16, 226, curses.COLOR_BLACK, curses.COLOR_YELLOW, _B),
    ),
    "amber_crt": _make_palette(
        "amber_crt",
        "Amber CRT",
        "Vintage phosphor amber & copper terminal glow",
        border=(130, -1, curses.COLOR_YELLOW, -1, _D),
        border_active=(214, -1, curses.COLOR_YELLOW, -1, _B),
        title=(220, -1, curses.COLOR_YELLOW, -1, _B),
        title_active=(226, -1, curses.COLOR_YELLOW, -1, _B),
        header=(221, -1, curses.COLOR_YELLOW, -1, _B),
        selected=(16, 214, curses.COLOR_BLACK, curses.COLOR_YELLOW, _B),
        row_selected=(229, 94, curses.COLOR_WHITE, curses.COLOR_YELLOW, 0),
        row_selected_dim=(221, 236, curses.COLOR_YELLOW, curses.COLOR_BLACK, _B),
        text_selection=(16, 220, curses.COLOR_BLACK, curses.COLOR_YELLOW, 0),
        search_match=(16, 229, curses.COLOR_BLACK, curses.COLOR_YELLOW, _B),
        bracket_match=(229, 94, curses.COLOR_WHITE, curses.COLOR_YELLOW, _B),
        staged_insert=(178, -1, curses.COLOR_GREEN, -1, _B),
        staged_update=(226, -1, curses.COLOR_YELLOW, -1, _B),
        staged_delete=(202, -1, curses.COLOR_RED, -1, _B),
        status_bar=(16, 214, curses.COLOR_BLACK, curses.COLOR_YELLOW, _B),
        status_clean=(220, -1, curses.COLOR_GREEN, -1, _B),
        status_staged=(226, -1, curses.COLOR_YELLOW, -1, _B),
        status_ro=(208, -1, curses.COLOR_RED, -1, _B),
        error=(202, -1, curses.COLOR_RED, -1, _B),
        warning=(226, -1, curses.COLOR_YELLOW, -1, _B),
        success=(220, -1, curses.COLOR_GREEN, -1, _B),
        sql_keyword=(214, -1, curses.COLOR_YELLOW, -1, _B),
        sql_string=(223, -1, curses.COLOR_WHITE, -1, 0),
        sql_number=(208, -1, curses.COLOR_RED, -1, 0),
        muted=(136, -1, curses.COLOR_YELLOW, -1, _D),
        modal_border=(220, -1, curses.COLOR_YELLOW, -1, _B),
        popup_bg=(222, 58, curses.COLOR_YELLOW, curses.COLOR_BLACK, 0),
        popup_selected=(16, 214, curses.COLOR_BLACK, curses.COLOR_YELLOW, _B),
    ),
    "crimson_ember": _make_palette(
        "crimson_ember",
        "Crimson Ember",
        "Dark charcoal with scarlet borders & gold highlights",
        border=(88, -1, curses.COLOR_RED, -1, _D),
        border_active=(196, -1, curses.COLOR_RED, -1, _B),
        title=(254, -1, curses.COLOR_WHITE, -1, _B),
        title_active=(203, -1, curses.COLOR_RED, -1, _B),
        header=(221, -1, curses.COLOR_YELLOW, -1, _B),
        selected=(16, 203, curses.COLOR_BLACK, curses.COLOR_RED, _B),
        row_selected=(255, 52, curses.COLOR_WHITE, curses.COLOR_RED, 0),
        row_selected_dim=(252, 236, curses.COLOR_WHITE, curses.COLOR_BLACK, _B),
        text_selection=(16, 215, curses.COLOR_BLACK, curses.COLOR_YELLOW, 0),
        search_match=(16, 226, curses.COLOR_BLACK, curses.COLOR_YELLOW, _B),
        bracket_match=(226, 52, curses.COLOR_YELLOW, curses.COLOR_RED, _B),
        staged_insert=(114, -1, curses.COLOR_GREEN, -1, _B),
        staged_update=(221, -1, curses.COLOR_YELLOW, -1, _B),
        staged_delete=(196, -1, curses.COLOR_RED, -1, _B),
        status_bar=(255, 88, curses.COLOR_WHITE, curses.COLOR_RED, _B),
        status_clean=(114, -1, curses.COLOR_GREEN, -1, _B),
        status_staged=(221, -1, curses.COLOR_YELLOW, -1, _B),
        status_ro=(216, -1, curses.COLOR_MAGENTA, -1, _B),
        error=(196, -1, curses.COLOR_RED, -1, _B),
        warning=(215, -1, curses.COLOR_YELLOW, -1, _B),
        success=(114, -1, curses.COLOR_GREEN, -1, _B),
        sql_keyword=(203, -1, curses.COLOR_RED, -1, _B),
        sql_string=(221, -1, curses.COLOR_YELLOW, -1, 0),
        sql_number=(215, -1, curses.COLOR_CYAN, -1, 0),
        muted=(243, -1, curses.COLOR_WHITE, -1, _D),
        modal_border=(215, -1, curses.COLOR_YELLOW, -1, _B),
        popup_bg=(254, 52, curses.COLOR_WHITE, curses.COLOR_RED, 0),
        popup_selected=(16, 221, curses.COLOR_BLACK, curses.COLOR_YELLOW, _B),
    ),
}


def list_themes() -> list[ThemePalette]:
    """Return all built-in themes in display order."""
    return list(THEMES.values())


def get_theme_palette(name: str) -> ThemePalette:
    """Resolve a theme key (case-insensitive), falling back to ``btop_dark``."""
    return THEMES.get(name.strip().lower(), THEMES["btop_dark"])


class Theme:
    """Manages curses color pairs for the active palette with monochrome fallback."""

    def __init__(self, theme_name: str = "btop_dark", *, monochrome: bool = False) -> None:
        self._palette: ThemePalette = get_theme_palette(theme_name)
        self._monochrome = monochrome
        self._color_enabled = False
        self._curses_ready = False
        self._attrs: dict[ColorRole, int] = {role: 0 for role in ColorRole}

    @property
    def name(self) -> str:
        return self._palette.key

    @property
    def display_name(self) -> str:
        return self._palette.name

    @property
    def palette(self) -> ThemePalette:
        return self._palette

    @property
    def color_enabled(self) -> bool:
        return self._color_enabled

    def set_theme(self, theme_name: str) -> None:
        """Switch active palette and immediately re-initialize curses color pairs if active."""
        self._palette = get_theme_palette(theme_name)
        if self._curses_ready:
            self._apply_palette()

    def init_curses(self) -> None:
        """Initialize curses color subsystem and load the active palette."""
        self._curses_ready = True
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
                self._default_bg = -1
            except curses.error:
                self._default_bg = curses.COLOR_BLACK
            self._apply_palette()
        except curses.error:
            self._color_enabled = False
            self._attrs = self._build_monochrome_attrs()

    def _apply_palette(self) -> None:
        if self._monochrome:
            self._attrs = self._build_monochrome_attrs()
            self._color_enabled = False
            return
        try:
            use_256 = getattr(curses, "COLORS", 8) >= 256
            default_bg = getattr(self, "_default_bg", -1)
            pair_id = 1
            for role, spec in self._palette.roles.items():
                fg256, bg256, fg8, bg8, extra = spec
                fg = fg256 if use_256 else fg8
                raw_bg = bg256 if use_256 else bg8
                bg = default_bg if raw_bg == -1 else raw_bg
                curses.init_pair(pair_id, fg, bg)
                self._attrs[role] = curses.color_pair(pair_id) | extra
                pair_id += 1
            self._attrs[ColorRole.DEFAULT] = 0
            self._color_enabled = True
        except curses.error:
            self._color_enabled = False
            self._attrs = self._build_monochrome_attrs()

    @staticmethod
    def _build_monochrome_attrs() -> dict[ColorRole, int]:
        return {
            ColorRole.DEFAULT: curses.A_NORMAL,
            ColorRole.BORDER: _D,
            ColorRole.BORDER_ACTIVE: _B,
            ColorRole.TITLE: curses.A_NORMAL,
            ColorRole.TITLE_ACTIVE: _B | _U,
            ColorRole.HEADER: _B,
            ColorRole.SELECTED: _R | _B,
            ColorRole.ROW_SELECTED: _R,
            ColorRole.ROW_SELECTED_DIM: _U,
            ColorRole.TEXT_SELECTION: _R,
            ColorRole.SEARCH_MATCH: _R | _U,
            ColorRole.BRACKET_MATCH: _B | _U,
            ColorRole.STAGED_INSERT: _B,
            ColorRole.STAGED_UPDATE: _U | _B,
            ColorRole.STAGED_DELETE: _R | _D,
            ColorRole.STATUS_BAR: _R,
            ColorRole.STATUS_CLEAN: _B,
            ColorRole.STATUS_STAGED: _B | _R,
            ColorRole.STATUS_RO: _B,
            ColorRole.ERROR: _R | _B,
            ColorRole.WARNING: _B,
            ColorRole.SUCCESS: _B,
            ColorRole.SQL_KEYWORD: _B,
            ColorRole.SQL_STRING: _U,
            ColorRole.SQL_NUMBER: _B,
            ColorRole.MUTED: _D,
            ColorRole.MODAL_BORDER: _B,
            ColorRole.POPUP_BG: curses.A_NORMAL,
            ColorRole.POPUP_SELECTED: _R | _B,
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
            value |= _B
        if reverse:
            value |= _R
        if underline:
            value |= _U
        if dim:
            value |= _D
        return value
