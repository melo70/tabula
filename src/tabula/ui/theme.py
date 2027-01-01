"""Curses theme catalog (13 built-in btop-styled themes) with per-card accents and bicolore list roles."""

from __future__ import annotations

import curses
from dataclasses import dataclass
from enum import Enum, auto


class ColorRole(Enum):
    """Semantic color roles for Tabula's btop-inspired separate-card UI."""

    DEFAULT = auto()
    BORDER = auto()
    BORDER_ACTIVE = auto()
    BORDER_SCHEMA = auto()
    BORDER_SQL = auto()
    BORDER_GRID = auto()
    BORDER_INSPECTOR = auto()
    HOTKEY = auto()
    TITLE = auto()
    TITLE_ACTIVE = auto()
    HEADER = auto()
    SELECTED = auto()
    ROW_SELECTED = auto()
    ROW_SELECTED_DIM = auto()
    # Bicolore / zebra & data-type color variations for lists & query results
    ROW_EVEN = auto()
    ROW_ODD = auto()
    COL_PK_EVEN = auto()
    COL_PK_ODD = auto()
    COL_PRIMARY_EVEN = auto()
    COL_PRIMARY_ODD = auto()
    COL_NUM_EVEN = auto()
    COL_NUM_ODD = auto()
    COL_NULL_EVEN = auto()
    COL_NULL_ODD = auto()
    # Editor & staging roles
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
    """Declarative palette supporting 256-color, 8-color, and monochrome terminals."""

    key: str
    name: str
    description: str
    roles: dict[ColorRole, ColorSpec]


_B = curses.A_BOLD
_D = curses.A_DIM
_U = curses.A_UNDERLINE
_R = curses.A_REVERSE


def _build_palette(
    key: str,
    name: str,
    description: str,
    *,
    # Per-card btop borders (Schema, SQL, Grid, Inspector, Active)
    b_schema: ColorSpec,
    b_sql: ColorSpec,
    b_grid: ColorSpec,
    b_insp: ColorSpec,
    b_active: ColorSpec,
    hotkey: ColorSpec,
    title: ColorSpec,
    title_active: ColorSpec,
    header: ColorSpec,
    selected: ColorSpec,
    row_sel: ColorSpec,
    row_sel_dim: ColorSpec,
    # Bicolore backgrounds (256-color zebra tint + 8-color fg distinction)
    zebra_bg_256: int,
    text_even_256: int,
    text_odd_256: int,
    pk_fg_256: int,
    pk_fg_8: int,
    prim_even_256: int,
    prim_odd_256: int,
    prim_fg_8: int,
    num_even_256: int,
    num_odd_256: int,
    num_fg_8: int,
    muted_fg_256: int,
    # Editor & status
    text_sel: ColorSpec,
    search_match: ColorSpec,
    bracket_match: ColorSpec,
    staged_ins: ColorSpec,
    staged_upd: ColorSpec,
    staged_del: ColorSpec,
    status_bar: ColorSpec,
    sql_kw: ColorSpec,
    sql_str: ColorSpec,
    sql_num: ColorSpec,
    modal_border: ColorSpec,
    popup_bg: ColorSpec,
    popup_sel: ColorSpec,
) -> ThemePalette:
    return ThemePalette(
        key=key,
        name=name,
        description=description,
        roles={
            ColorRole.BORDER: b_schema,
            ColorRole.BORDER_ACTIVE: b_active,
            ColorRole.BORDER_SCHEMA: b_schema,
            ColorRole.BORDER_SQL: b_sql,
            ColorRole.BORDER_GRID: b_grid,
            ColorRole.BORDER_INSPECTOR: b_insp,
            ColorRole.HOTKEY: hotkey,
            ColorRole.TITLE: title,
            ColorRole.TITLE_ACTIVE: title_active,
            ColorRole.HEADER: header,
            ColorRole.SELECTED: selected,
            ColorRole.ROW_SELECTED: row_sel,
            ColorRole.ROW_SELECTED_DIM: row_sel_dim,
            # Bicolore row & column roles
            ColorRole.ROW_EVEN: (text_even_256, -1, curses.COLOR_WHITE, -1, 0),
            ColorRole.ROW_ODD: (text_odd_256, zebra_bg_256, curses.COLOR_CYAN, -1, 0),
            ColorRole.COL_PK_EVEN: (pk_fg_256, -1, pk_fg_8, -1, _B),
            ColorRole.COL_PK_ODD: (pk_fg_256, zebra_bg_256, pk_fg_8, -1, _B),
            ColorRole.COL_PRIMARY_EVEN: (prim_even_256, -1, prim_fg_8, -1, 0),
            ColorRole.COL_PRIMARY_ODD: (prim_odd_256, zebra_bg_256, prim_fg_8, -1, _B),
            ColorRole.COL_NUM_EVEN: (num_even_256, -1, num_fg_8, -1, 0),
            ColorRole.COL_NUM_ODD: (num_odd_256, zebra_bg_256, num_fg_8, -1, _B),
            ColorRole.COL_NULL_EVEN: (muted_fg_256, -1, curses.COLOR_WHITE, -1, _D),
            ColorRole.COL_NULL_ODD: (muted_fg_256, zebra_bg_256, curses.COLOR_WHITE, -1, _D),
            # Editor, staging & chrome
            ColorRole.TEXT_SELECTION: text_sel,
            ColorRole.SEARCH_MATCH: search_match,
            ColorRole.BRACKET_MATCH: bracket_match,
            ColorRole.STAGED_INSERT: staged_ins,
            ColorRole.STAGED_UPDATE: staged_upd,
            ColorRole.STAGED_DELETE: staged_del,
            ColorRole.STATUS_BAR: status_bar,
            ColorRole.STATUS_CLEAN: staged_ins,
            ColorRole.STATUS_STAGED: staged_upd,
            ColorRole.STATUS_RO: hotkey,
            ColorRole.ERROR: staged_del,
            ColorRole.WARNING: staged_upd,
            ColorRole.SUCCESS: staged_ins,
            ColorRole.SQL_KEYWORD: sql_kw,
            ColorRole.SQL_STRING: sql_str,
            ColorRole.SQL_NUMBER: sql_num,
            ColorRole.MUTED: (muted_fg_256, -1, curses.COLOR_WHITE, -1, _D),
            ColorRole.MODAL_BORDER: modal_border,
            ColorRole.POPUP_BG: popup_bg,
            ColorRole.POPUP_SELECTED: popup_sel,
        },
    )


THEMES: dict[str, ThemePalette] = {
    "btop_dark": _build_palette(
        "btop_dark",
        "btop Default",
        "Authentic btop cards: sage, olive, indigo & coral borders with emerald lists",
        b_schema=(103, -1, curses.COLOR_BLUE, -1, 0),      # indigo like btop net
        b_sql=(108, -1, curses.COLOR_GREEN, -1, 0),        # sage like btop cpu
        b_grid=(131, -1, curses.COLOR_RED, -1, 0),         # muted coral like btop proc
        b_insp=(143, -1, curses.COLOR_YELLOW, -1, 0),      # olive gold like btop mem
        b_active=(81, -1, curses.COLOR_CYAN, -1, _B),
        hotkey=(203, -1, curses.COLOR_RED, -1, _B),        # signature btop red hotkey
        title=(255, -1, curses.COLOR_WHITE, -1, _B),
        title_active=(255, -1, curses.COLOR_WHITE, -1, _B),
        header=(255, -1, curses.COLOR_WHITE, -1, _B),
        selected=(16, 114, curses.COLOR_BLACK, curses.COLOR_GREEN, _B),
        row_sel=(255, 88, curses.COLOR_WHITE, curses.COLOR_RED, _B),   # btop dark crimson row bar
        row_sel_dim=(253, 237, curses.COLOR_WHITE, curses.COLOR_BLACK, _B),
        zebra_bg_256=234,
        text_even_256=252,
        text_odd_256=248,
        pk_fg_256=255,
        pk_fg_8=curses.COLOR_WHITE,
        prim_even_256=78,    # btop proc emerald green
        prim_odd_256=114,    # lighter mint alternation
        prim_fg_8=curses.COLOR_GREEN,
        num_even_256=80,     # turquoise metrics
        num_odd_256=116,     # ice cyan alternation
        num_fg_8=curses.COLOR_CYAN,
        muted_fg_256=243,
        text_sel=(16, 117, curses.COLOR_BLACK, curses.COLOR_CYAN, 0),
        search_match=(16, 220, curses.COLOR_BLACK, curses.COLOR_YELLOW, _B),
        bracket_match=(226, 88, curses.COLOR_YELLOW, curses.COLOR_RED, _B),
        staged_ins=(82, -1, curses.COLOR_GREEN, -1, _B),
        staged_upd=(220, -1, curses.COLOR_YELLOW, -1, _B),
        staged_del=(203, -1, curses.COLOR_RED, -1, _B),
        status_bar=(250, -1, curses.COLOR_WHITE, -1, 0),
        sql_kw=(203, -1, curses.COLOR_RED, -1, _B),
        sql_str=(114, -1, curses.COLOR_GREEN, -1, 0),
        sql_num=(221, -1, curses.COLOR_YELLOW, -1, 0),
        modal_border=(114, -1, curses.COLOR_GREEN, -1, _B),
        popup_bg=(253, 235, curses.COLOR_WHITE, curses.COLOR_BLACK, 0),
        popup_sel=(16, 114, curses.COLOR_BLACK, curses.COLOR_GREEN, _B),
    ),
    "dracula": _build_palette(
        "dracula",
        "Dracula",
        "Vibrant purple, pink, cyan & neon green dark theme",
        b_schema=(61, -1, curses.COLOR_BLUE, -1, 0),
        b_sql=(141, -1, curses.COLOR_MAGENTA, -1, 0),
        b_grid=(212, -1, curses.COLOR_RED, -1, 0),
        b_insp=(117, -1, curses.COLOR_CYAN, -1, 0),
        b_active=(212, -1, curses.COLOR_MAGENTA, -1, _B),
        hotkey=(212, -1, curses.COLOR_MAGENTA, -1, _B),
        title=(255, -1, curses.COLOR_WHITE, -1, _B),
        title_active=(228, -1, curses.COLOR_YELLOW, -1, _B),
        header=(228, -1, curses.COLOR_YELLOW, -1, _B),
        selected=(16, 212, curses.COLOR_BLACK, curses.COLOR_MAGENTA, _B),
        row_sel=(255, 54, curses.COLOR_WHITE, curses.COLOR_MAGENTA, _B),
        row_sel_dim=(252, 236, curses.COLOR_WHITE, curses.COLOR_BLACK, _B),
        zebra_bg_256=235,
        text_even_256=255,
        text_odd_256=250,
        pk_fg_256=141,
        pk_fg_8=curses.COLOR_MAGENTA,
        prim_even_256=84,
        prim_odd_256=120,
        prim_fg_8=curses.COLOR_GREEN,
        num_even_256=117,
        num_odd_256=159,
        num_fg_8=curses.COLOR_CYAN,
        muted_fg_256=103,
        text_sel=(16, 141, curses.COLOR_BLACK, curses.COLOR_MAGENTA, 0),
        search_match=(16, 228, curses.COLOR_BLACK, curses.COLOR_YELLOW, _B),
        bracket_match=(84, 54, curses.COLOR_GREEN, curses.COLOR_MAGENTA, _B),
        staged_ins=(84, -1, curses.COLOR_GREEN, -1, _B),
        staged_upd=(228, -1, curses.COLOR_YELLOW, -1, _B),
        staged_del=(203, -1, curses.COLOR_RED, -1, _B),
        status_bar=(253, -1, curses.COLOR_WHITE, -1, 0),
        sql_kw=(212, -1, curses.COLOR_MAGENTA, -1, _B),
        sql_str=(228, -1, curses.COLOR_YELLOW, -1, 0),
        sql_num=(141, -1, curses.COLOR_CYAN, -1, 0),
        modal_border=(117, -1, curses.COLOR_CYAN, -1, _B),
        popup_bg=(255, 236, curses.COLOR_WHITE, curses.COLOR_BLACK, 0),
        popup_sel=(16, 212, curses.COLOR_BLACK, curses.COLOR_MAGENTA, _B),
    ),
    "nord": _build_palette(
        "nord",
        "Nord",
        "Arctic frost blues, glacier cyan & soft aurora accents",
        b_schema=(67, -1, curses.COLOR_BLUE, -1, 0),
        b_sql=(109, -1, curses.COLOR_CYAN, -1, 0),
        b_grid=(139, -1, curses.COLOR_MAGENTA, -1, 0),
        b_insp=(108, -1, curses.COLOR_GREEN, -1, 0),
        b_active=(116, -1, curses.COLOR_CYAN, -1, _B),
        hotkey=(167, -1, curses.COLOR_RED, -1, _B),
        title=(254, -1, curses.COLOR_WHITE, -1, _B),
        title_active=(116, -1, curses.COLOR_CYAN, -1, _B),
        header=(222, -1, curses.COLOR_YELLOW, -1, _B),
        selected=(16, 116, curses.COLOR_BLACK, curses.COLOR_CYAN, _B),
        row_sel=(255, 24, curses.COLOR_WHITE, curses.COLOR_BLUE, _B),
        row_sel_dim=(252, 236, curses.COLOR_WHITE, curses.COLOR_BLACK, _B),
        zebra_bg_256=235,
        text_even_256=254,
        text_odd_256=250,
        pk_fg_256=116,
        pk_fg_8=curses.COLOR_CYAN,
        prim_even_256=108,
        prim_odd_256=150,
        prim_fg_8=curses.COLOR_GREEN,
        num_even_256=110,
        num_odd_256=152,
        num_fg_8=curses.COLOR_BLUE,
        muted_fg_256=103,
        text_sel=(16, 110, curses.COLOR_BLACK, curses.COLOR_CYAN, 0),
        search_match=(16, 222, curses.COLOR_BLACK, curses.COLOR_YELLOW, _B),
        bracket_match=(222, 24, curses.COLOR_YELLOW, curses.COLOR_BLUE, _B),
        staged_ins=(108, -1, curses.COLOR_GREEN, -1, _B),
        staged_upd=(222, -1, curses.COLOR_YELLOW, -1, _B),
        staged_del=(167, -1, curses.COLOR_RED, -1, _B),
        status_bar=(253, -1, curses.COLOR_WHITE, -1, 0),
        sql_kw=(110, -1, curses.COLOR_CYAN, -1, _B),
        sql_str=(108, -1, curses.COLOR_GREEN, -1, 0),
        sql_num=(139, -1, curses.COLOR_MAGENTA, -1, 0),
        modal_border=(116, -1, curses.COLOR_CYAN, -1, _B),
        popup_bg=(254, 236, curses.COLOR_WHITE, curses.COLOR_BLACK, 0),
        popup_sel=(16, 116, curses.COLOR_BLACK, curses.COLOR_CYAN, _B),
    ),
    "gruvbox": _build_palette(
        "gruvbox",
        "Gruvbox Dark",
        "Warm retro amber, olive green & terracotta cards",
        b_schema=(109, -1, curses.COLOR_CYAN, -1, 0),
        b_sql=(142, -1, curses.COLOR_GREEN, -1, 0),
        b_grid=(167, -1, curses.COLOR_RED, -1, 0),
        b_insp=(214, -1, curses.COLOR_YELLOW, -1, 0),
        b_active=(214, -1, curses.COLOR_YELLOW, -1, _B),
        hotkey=(167, -1, curses.COLOR_RED, -1, _B),
        title=(223, -1, curses.COLOR_WHITE, -1, _B),
        title_active=(214, -1, curses.COLOR_YELLOW, -1, _B),
        header=(214, -1, curses.COLOR_YELLOW, -1, _B),
        selected=(16, 214, curses.COLOR_BLACK, curses.COLOR_YELLOW, _B),
        row_sel=(223, 94, curses.COLOR_WHITE, curses.COLOR_RED, _B),
        row_sel_dim=(223, 236, curses.COLOR_WHITE, curses.COLOR_BLACK, _B),
        zebra_bg_256=235,
        text_even_256=223,
        text_odd_256=250,
        pk_fg_256=214,
        pk_fg_8=curses.COLOR_YELLOW,
        prim_even_256=142,
        prim_odd_256=184,
        prim_fg_8=curses.COLOR_GREEN,
        num_even_256=109,
        num_odd_256=151,
        num_fg_8=curses.COLOR_CYAN,
        muted_fg_256=245,
        text_sel=(16, 208, curses.COLOR_BLACK, curses.COLOR_YELLOW, 0),
        search_match=(16, 226, curses.COLOR_BLACK, curses.COLOR_YELLOW, _B),
        bracket_match=(226, 94, curses.COLOR_YELLOW, curses.COLOR_RED, _B),
        staged_ins=(142, -1, curses.COLOR_GREEN, -1, _B),
        staged_upd=(214, -1, curses.COLOR_YELLOW, -1, _B),
        staged_del=(167, -1, curses.COLOR_RED, -1, _B),
        status_bar=(223, -1, curses.COLOR_WHITE, -1, 0),
        sql_kw=(167, -1, curses.COLOR_RED, -1, _B),
        sql_str=(142, -1, curses.COLOR_GREEN, -1, 0),
        sql_num=(175, -1, curses.COLOR_MAGENTA, -1, 0),
        modal_border=(214, -1, curses.COLOR_YELLOW, -1, _B),
        popup_bg=(223, 235, curses.COLOR_WHITE, curses.COLOR_BLACK, 0),
        popup_sel=(16, 214, curses.COLOR_BLACK, curses.COLOR_YELLOW, _B),
    ),
    "monokai": _build_palette(
        "monokai",
        "Monokai Pro",
        "High-contrast neon pink, lime green & warm gold cards",
        b_schema=(81, -1, curses.COLOR_CYAN, -1, 0),
        b_sql=(148, -1, curses.COLOR_GREEN, -1, 0),
        b_grid=(197, -1, curses.COLOR_MAGENTA, -1, 0),
        b_insp=(208, -1, curses.COLOR_YELLOW, -1, 0),
        b_active=(197, -1, curses.COLOR_MAGENTA, -1, _B),
        hotkey=(197, -1, curses.COLOR_RED, -1, _B),
        title=(255, -1, curses.COLOR_WHITE, -1, _B),
        title_active=(227, -1, curses.COLOR_YELLOW, -1, _B),
        header=(227, -1, curses.COLOR_YELLOW, -1, _B),
        selected=(16, 148, curses.COLOR_BLACK, curses.COLOR_GREEN, _B),
        row_sel=(255, 89, curses.COLOR_WHITE, curses.COLOR_MAGENTA, _B),
        row_sel_dim=(252, 236, curses.COLOR_WHITE, curses.COLOR_BLACK, _B),
        zebra_bg_256=235,
        text_even_256=255,
        text_odd_256=250,
        pk_fg_256=141,
        pk_fg_8=curses.COLOR_MAGENTA,
        prim_even_256=148,
        prim_odd_256=190,
        prim_fg_8=curses.COLOR_GREEN,
        num_even_256=81,
        num_odd_256=117,
        num_fg_8=curses.COLOR_CYAN,
        muted_fg_256=243,
        text_sel=(16, 197, curses.COLOR_BLACK, curses.COLOR_MAGENTA, 0),
        search_match=(16, 227, curses.COLOR_BLACK, curses.COLOR_YELLOW, _B),
        bracket_match=(81, 89, curses.COLOR_CYAN, curses.COLOR_MAGENTA, _B),
        staged_ins=(148, -1, curses.COLOR_GREEN, -1, _B),
        staged_upd=(208, -1, curses.COLOR_YELLOW, -1, _B),
        staged_del=(197, -1, curses.COLOR_RED, -1, _B),
        status_bar=(254, -1, curses.COLOR_WHITE, -1, 0),
        sql_kw=(197, -1, curses.COLOR_MAGENTA, -1, _B),
        sql_str=(227, -1, curses.COLOR_YELLOW, -1, 0),
        sql_num=(141, -1, curses.COLOR_CYAN, -1, 0),
        modal_border=(81, -1, curses.COLOR_CYAN, -1, _B),
        popup_bg=(255, 235, curses.COLOR_WHITE, curses.COLOR_BLACK, 0),
        popup_sel=(16, 148, curses.COLOR_BLACK, curses.COLOR_GREEN, _B),
    ),
    "tokyo_night": _build_palette(
        "tokyo_night",
        "Tokyo Night",
        "Midnight indigo, electric blue, violet & turquoise",
        b_schema=(68, -1, curses.COLOR_BLUE, -1, 0),
        b_sql=(111, -1, curses.COLOR_CYAN, -1, 0),
        b_grid=(141, -1, curses.COLOR_MAGENTA, -1, 0),
        b_insp=(114, -1, curses.COLOR_GREEN, -1, 0),
        b_active=(117, -1, curses.COLOR_CYAN, -1, _B),
        hotkey=(204, -1, curses.COLOR_RED, -1, _B),
        title=(254, -1, curses.COLOR_WHITE, -1, _B),
        title_active=(117, -1, curses.COLOR_CYAN, -1, _B),
        header=(117, -1, curses.COLOR_CYAN, -1, _B),
        selected=(16, 111, curses.COLOR_BLACK, curses.COLOR_CYAN, _B),
        row_sel=(255, 18, curses.COLOR_WHITE, curses.COLOR_BLUE, _B),
        row_sel_dim=(252, 236, curses.COLOR_WHITE, curses.COLOR_BLACK, _B),
        zebra_bg_256=234,
        text_even_256=254,
        text_odd_256=250,
        pk_fg_256=141,
        pk_fg_8=curses.COLOR_MAGENTA,
        prim_even_256=114,
        prim_odd_256=150,
        prim_fg_8=curses.COLOR_GREEN,
        num_even_256=117,
        num_odd_256=153,
        num_fg_8=curses.COLOR_CYAN,
        muted_fg_256=60,
        text_sel=(16, 141, curses.COLOR_BLACK, curses.COLOR_MAGENTA, 0),
        search_match=(16, 222, curses.COLOR_BLACK, curses.COLOR_YELLOW, _B),
        bracket_match=(117, 18, curses.COLOR_CYAN, curses.COLOR_BLUE, _B),
        staged_ins=(114, -1, curses.COLOR_GREEN, -1, _B),
        staged_upd=(222, -1, curses.COLOR_YELLOW, -1, _B),
        staged_del=(204, -1, curses.COLOR_RED, -1, _B),
        status_bar=(253, -1, curses.COLOR_WHITE, -1, 0),
        sql_kw=(141, -1, curses.COLOR_MAGENTA, -1, _B),
        sql_str=(114, -1, curses.COLOR_GREEN, -1, 0),
        sql_num=(215, -1, curses.COLOR_YELLOW, -1, 0),
        modal_border=(141, -1, curses.COLOR_MAGENTA, -1, _B),
        popup_bg=(254, 17, curses.COLOR_WHITE, curses.COLOR_BLUE, 0),
        popup_sel=(16, 111, curses.COLOR_BLACK, curses.COLOR_CYAN, _B),
    ),
    "catppuccin": _build_palette(
        "catppuccin",
        "Catppuccin Mocha",
        "Pastel lavender, mint, peach & flamingo cards",
        b_schema=(147, -1, curses.COLOR_BLUE, -1, 0),
        b_sql=(151, -1, curses.COLOR_GREEN, -1, 0),
        b_grid=(211, -1, curses.COLOR_RED, -1, 0),
        b_insp=(216, -1, curses.COLOR_YELLOW, -1, 0),
        b_active=(183, -1, curses.COLOR_MAGENTA, -1, _B),
        hotkey=(211, -1, curses.COLOR_RED, -1, _B),
        title=(254, -1, curses.COLOR_WHITE, -1, _B),
        title_active=(183, -1, curses.COLOR_MAGENTA, -1, _B),
        header=(216, -1, curses.COLOR_YELLOW, -1, _B),
        selected=(16, 183, curses.COLOR_BLACK, curses.COLOR_MAGENTA, _B),
        row_sel=(255, 60, curses.COLOR_WHITE, curses.COLOR_BLUE, _B),
        row_sel_dim=(252, 236, curses.COLOR_WHITE, curses.COLOR_BLACK, _B),
        zebra_bg_256=235,
        text_even_256=254,
        text_odd_256=250,
        pk_fg_256=183,
        pk_fg_8=curses.COLOR_MAGENTA,
        prim_even_256=151,
        prim_odd_256=158,
        prim_fg_8=curses.COLOR_GREEN,
        num_even_256=216,
        num_odd_256=223,
        num_fg_8=curses.COLOR_YELLOW,
        muted_fg_256=103,
        text_sel=(16, 153, curses.COLOR_BLACK, curses.COLOR_CYAN, 0),
        search_match=(16, 223, curses.COLOR_BLACK, curses.COLOR_YELLOW, _B),
        bracket_match=(216, 60, curses.COLOR_YELLOW, curses.COLOR_BLUE, _B),
        staged_ins=(151, -1, curses.COLOR_GREEN, -1, _B),
        staged_upd=(223, -1, curses.COLOR_YELLOW, -1, _B),
        staged_del=(211, -1, curses.COLOR_RED, -1, _B),
        status_bar=(254, -1, curses.COLOR_WHITE, -1, 0),
        sql_kw=(183, -1, curses.COLOR_MAGENTA, -1, _B),
        sql_str=(151, -1, curses.COLOR_GREEN, -1, 0),
        sql_num=(216, -1, curses.COLOR_YELLOW, -1, 0),
        modal_border=(153, -1, curses.COLOR_CYAN, -1, _B),
        popup_bg=(254, 236, curses.COLOR_WHITE, curses.COLOR_BLACK, 0),
        popup_sel=(16, 183, curses.COLOR_BLACK, curses.COLOR_MAGENTA, _B),
    ),
    "solarized_dark": _build_palette(
        "solarized_dark",
        "Solarized Dark",
        "Precision teal, warm gold, cobalt & crimson cards",
        b_schema=(33, -1, curses.COLOR_BLUE, -1, 0),
        b_sql=(64, -1, curses.COLOR_GREEN, -1, 0),
        b_grid=(136, -1, curses.COLOR_YELLOW, -1, 0),
        b_insp=(37, -1, curses.COLOR_CYAN, -1, 0),
        b_active=(37, -1, curses.COLOR_CYAN, -1, _B),
        hotkey=(160, -1, curses.COLOR_RED, -1, _B),
        title=(252, -1, curses.COLOR_WHITE, -1, _B),
        title_active=(37, -1, curses.COLOR_CYAN, -1, _B),
        header=(136, -1, curses.COLOR_YELLOW, -1, _B),
        selected=(16, 37, curses.COLOR_BLACK, curses.COLOR_CYAN, _B),
        row_sel=(254, 23, curses.COLOR_WHITE, curses.COLOR_CYAN, _B),
        row_sel_dim=(250, 236, curses.COLOR_WHITE, curses.COLOR_BLACK, _B),
        zebra_bg_256=234,
        text_even_256=252,
        text_odd_256=248,
        pk_fg_256=33,
        pk_fg_8=curses.COLOR_BLUE,
        prim_even_256=64,
        prim_odd_256=107,
        prim_fg_8=curses.COLOR_GREEN,
        num_even_256=37,
        num_odd_256=73,
        num_fg_8=curses.COLOR_CYAN,
        muted_fg_256=242,
        text_sel=(16, 136, curses.COLOR_BLACK, curses.COLOR_YELLOW, 0),
        search_match=(16, 178, curses.COLOR_BLACK, curses.COLOR_YELLOW, _B),
        bracket_match=(136, 23, curses.COLOR_YELLOW, curses.COLOR_CYAN, _B),
        staged_ins=(64, -1, curses.COLOR_GREEN, -1, _B),
        staged_upd=(136, -1, curses.COLOR_YELLOW, -1, _B),
        staged_del=(160, -1, curses.COLOR_RED, -1, _B),
        status_bar=(250, -1, curses.COLOR_WHITE, -1, 0),
        sql_kw=(33, -1, curses.COLOR_BLUE, -1, _B),
        sql_str=(37, -1, curses.COLOR_CYAN, -1, 0),
        sql_num=(166, -1, curses.COLOR_YELLOW, -1, 0),
        modal_border=(136, -1, curses.COLOR_YELLOW, -1, _B),
        popup_bg=(254, 23, curses.COLOR_WHITE, curses.COLOR_BLACK, 0),
        popup_sel=(16, 37, curses.COLOR_BLACK, curses.COLOR_CYAN, _B),
    ),
    "one_dark": _build_palette(
        "one_dark",
        "One Dark",
        "Sky blue, orchid purple, sage & gold editor palette",
        b_schema=(75, -1, curses.COLOR_BLUE, -1, 0),
        b_sql=(114, -1, curses.COLOR_GREEN, -1, 0),
        b_grid=(176, -1, curses.COLOR_MAGENTA, -1, 0),
        b_insp=(180, -1, curses.COLOR_YELLOW, -1, 0),
        b_active=(75, -1, curses.COLOR_CYAN, -1, _B),
        hotkey=(204, -1, curses.COLOR_RED, -1, _B),
        title=(253, -1, curses.COLOR_WHITE, -1, _B),
        title_active=(75, -1, curses.COLOR_CYAN, -1, _B),
        header=(180, -1, curses.COLOR_YELLOW, -1, _B),
        selected=(16, 75, curses.COLOR_BLACK, curses.COLOR_CYAN, _B),
        row_sel=(255, 24, curses.COLOR_WHITE, curses.COLOR_BLUE, _B),
        row_sel_dim=(252, 236, curses.COLOR_WHITE, curses.COLOR_BLACK, _B),
        zebra_bg_256=235,
        text_even_256=253,
        text_odd_256=249,
        pk_fg_256=75,
        pk_fg_8=curses.COLOR_CYAN,
        prim_even_256=114,
        prim_odd_256=150,
        prim_fg_8=curses.COLOR_GREEN,
        num_even_256=180,
        num_odd_256=216,
        num_fg_8=curses.COLOR_YELLOW,
        muted_fg_256=244,
        text_sel=(16, 176, curses.COLOR_BLACK, curses.COLOR_MAGENTA, 0),
        search_match=(16, 180, curses.COLOR_BLACK, curses.COLOR_YELLOW, _B),
        bracket_match=(75, 24, curses.COLOR_CYAN, curses.COLOR_BLUE, _B),
        staged_ins=(114, -1, curses.COLOR_GREEN, -1, _B),
        staged_upd=(180, -1, curses.COLOR_YELLOW, -1, _B),
        staged_del=(204, -1, curses.COLOR_RED, -1, _B),
        status_bar=(253, -1, curses.COLOR_WHITE, -1, 0),
        sql_kw=(176, -1, curses.COLOR_MAGENTA, -1, _B),
        sql_str=(114, -1, curses.COLOR_GREEN, -1, 0),
        sql_num=(173, -1, curses.COLOR_YELLOW, -1, 0),
        modal_border=(176, -1, curses.COLOR_MAGENTA, -1, _B),
        popup_bg=(253, 236, curses.COLOR_WHITE, curses.COLOR_BLACK, 0),
        popup_sel=(16, 75, curses.COLOR_BLACK, curses.COLOR_CYAN, _B),
    ),
    "matrix": _build_palette(
        "matrix",
        "Matrix Terminal",
        "Phosphor green mainframe cards with bicolore emerald rows",
        b_schema=(28, -1, curses.COLOR_GREEN, -1, 0),
        b_sql=(34, -1, curses.COLOR_GREEN, -1, 0),
        b_grid=(40, -1, curses.COLOR_GREEN, -1, 0),
        b_insp=(29, -1, curses.COLOR_CYAN, -1, 0),
        b_active=(46, -1, curses.COLOR_GREEN, -1, _B),
        hotkey=(118, -1, curses.COLOR_YELLOW, -1, _B),
        title=(82, -1, curses.COLOR_GREEN, -1, _B),
        title_active=(154, -1, curses.COLOR_GREEN, -1, _B),
        header=(118, -1, curses.COLOR_GREEN, -1, _B),
        selected=(16, 46, curses.COLOR_BLACK, curses.COLOR_GREEN, _B),
        row_sel=(190, 22, curses.COLOR_WHITE, curses.COLOR_GREEN, _B),
        row_sel_dim=(77, 235, curses.COLOR_GREEN, curses.COLOR_BLACK, _B),
        zebra_bg_256=234,
        text_even_256=77,
        text_odd_256=41,
        pk_fg_256=154,
        pk_fg_8=curses.COLOR_WHITE,
        prim_even_256=46,
        prim_odd_256=82,
        prim_fg_8=curses.COLOR_GREEN,
        num_even_256=118,
        num_odd_256=155,
        num_fg_8=curses.COLOR_CYAN,
        muted_fg_256=28,
        text_sel=(16, 82, curses.COLOR_BLACK, curses.COLOR_GREEN, 0),
        search_match=(16, 190, curses.COLOR_BLACK, curses.COLOR_YELLOW, _B),
        bracket_match=(226, 22, curses.COLOR_YELLOW, curses.COLOR_GREEN, _B),
        staged_ins=(46, -1, curses.COLOR_GREEN, -1, _B),
        staged_upd=(226, -1, curses.COLOR_YELLOW, -1, _B),
        staged_del=(196, -1, curses.COLOR_RED, -1, _B),
        status_bar=(82, -1, curses.COLOR_GREEN, -1, 0),
        sql_kw=(82, -1, curses.COLOR_GREEN, -1, _B),
        sql_str=(156, -1, curses.COLOR_CYAN, -1, 0),
        sql_num=(190, -1, curses.COLOR_YELLOW, -1, 0),
        modal_border=(82, -1, curses.COLOR_GREEN, -1, _B),
        popup_bg=(82, 22, curses.COLOR_GREEN, curses.COLOR_BLACK, 0),
        popup_sel=(16, 46, curses.COLOR_BLACK, curses.COLOR_GREEN, _B),
    ),
    "cyberpunk": _build_palette(
        "cyberpunk",
        "Cyberpunk Neon",
        "Electric magenta, laser cyan & blazing gold cards",
        b_schema=(39, -1, curses.COLOR_CYAN, -1, 0),
        b_sql=(165, -1, curses.COLOR_MAGENTA, -1, 0),
        b_grid=(198, -1, curses.COLOR_RED, -1, 0),
        b_insp=(220, -1, curses.COLOR_YELLOW, -1, 0),
        b_active=(51, -1, curses.COLOR_CYAN, -1, _B),
        hotkey=(226, -1, curses.COLOR_YELLOW, -1, _B),
        title=(51, -1, curses.COLOR_CYAN, -1, _B),
        title_active=(226, -1, curses.COLOR_YELLOW, -1, _B),
        header=(226, -1, curses.COLOR_YELLOW, -1, _B),
        selected=(16, 201, curses.COLOR_BLACK, curses.COLOR_MAGENTA, _B),
        row_sel=(255, 53, curses.COLOR_WHITE, curses.COLOR_MAGENTA, _B),
        row_sel_dim=(252, 236, curses.COLOR_WHITE, curses.COLOR_BLACK, _B),
        zebra_bg_256=234,
        text_even_256=255,
        text_odd_256=195,
        pk_fg_256=226,
        pk_fg_8=curses.COLOR_YELLOW,
        prim_even_256=51,
        prim_odd_256=87,
        prim_fg_8=curses.COLOR_CYAN,
        num_even_256=201,
        num_odd_256=213,
        num_fg_8=curses.COLOR_MAGENTA,
        muted_fg_256=132,
        text_sel=(16, 51, curses.COLOR_BLACK, curses.COLOR_CYAN, 0),
        search_match=(16, 226, curses.COLOR_BLACK, curses.COLOR_YELLOW, _B),
        bracket_match=(51, 53, curses.COLOR_CYAN, curses.COLOR_MAGENTA, _B),
        staged_ins=(48, -1, curses.COLOR_GREEN, -1, _B),
        staged_upd=(226, -1, curses.COLOR_YELLOW, -1, _B),
        staged_del=(197, -1, curses.COLOR_RED, -1, _B),
        status_bar=(51, -1, curses.COLOR_CYAN, -1, 0),
        sql_kw=(201, -1, curses.COLOR_MAGENTA, -1, _B),
        sql_str=(51, -1, curses.COLOR_CYAN, -1, 0),
        sql_num=(226, -1, curses.COLOR_YELLOW, -1, 0),
        modal_border=(51, -1, curses.COLOR_CYAN, -1, _B),
        popup_bg=(255, 53, curses.COLOR_WHITE, curses.COLOR_MAGENTA, 0),
        popup_sel=(16, 226, curses.COLOR_BLACK, curses.COLOR_YELLOW, _B),
    ),
    "amber_crt": _build_palette(
        "amber_crt",
        "Amber CRT",
        "Vintage phosphor amber & copper retro terminal",
        b_schema=(130, -1, curses.COLOR_YELLOW, -1, 0),
        b_sql=(172, -1, curses.COLOR_YELLOW, -1, 0),
        b_grid=(166, -1, curses.COLOR_RED, -1, 0),
        b_insp=(178, -1, curses.COLOR_YELLOW, -1, 0),
        b_active=(220, -1, curses.COLOR_YELLOW, -1, _B),
        hotkey=(202, -1, curses.COLOR_RED, -1, _B),
        title=(220, -1, curses.COLOR_YELLOW, -1, _B),
        title_active=(229, -1, curses.COLOR_YELLOW, -1, _B),
        header=(221, -1, curses.COLOR_YELLOW, -1, _B),
        selected=(16, 214, curses.COLOR_BLACK, curses.COLOR_YELLOW, _B),
        row_sel=(229, 94, curses.COLOR_WHITE, curses.COLOR_YELLOW, _B),
        row_sel_dim=(221, 236, curses.COLOR_YELLOW, curses.COLOR_BLACK, _B),
        zebra_bg_256=234,
        text_even_256=222,
        text_odd_256=179,
        pk_fg_256=229,
        pk_fg_8=curses.COLOR_WHITE,
        prim_even_256=214,
        prim_odd_256=220,
        prim_fg_8=curses.COLOR_YELLOW,
        num_even_256=208,
        num_odd_256=215,
        num_fg_8=curses.COLOR_RED,
        muted_fg_256=136,
        text_sel=(16, 220, curses.COLOR_BLACK, curses.COLOR_YELLOW, 0),
        search_match=(16, 229, curses.COLOR_BLACK, curses.COLOR_YELLOW, _B),
        bracket_match=(229, 94, curses.COLOR_WHITE, curses.COLOR_YELLOW, _B),
        staged_ins=(178, -1, curses.COLOR_GREEN, -1, _B),
        staged_upd=(226, -1, curses.COLOR_YELLOW, -1, _B),
        staged_del=(202, -1, curses.COLOR_RED, -1, _B),
        status_bar=(220, -1, curses.COLOR_YELLOW, -1, 0),
        sql_kw=(214, -1, curses.COLOR_YELLOW, -1, _B),
        sql_str=(223, -1, curses.COLOR_WHITE, -1, 0),
        sql_num=(208, -1, curses.COLOR_RED, -1, 0),
        modal_border=(220, -1, curses.COLOR_YELLOW, -1, _B),
        popup_bg=(222, 58, curses.COLOR_YELLOW, curses.COLOR_BLACK, 0),
        popup_sel=(16, 214, curses.COLOR_BLACK, curses.COLOR_YELLOW, _B),
    ),
    "crimson_ember": _build_palette(
        "crimson_ember",
        "Crimson Ember",
        "Charcoal cards with scarlet, ember gold & ruby accents",
        b_schema=(95, -1, curses.COLOR_MAGENTA, -1, 0),
        b_sql=(130, -1, curses.COLOR_YELLOW, -1, 0),
        b_grid=(160, -1, curses.COLOR_RED, -1, 0),
        b_insp=(137, -1, curses.COLOR_YELLOW, -1, 0),
        b_active=(203, -1, curses.COLOR_RED, -1, _B),
        hotkey=(221, -1, curses.COLOR_YELLOW, -1, _B),
        title=(254, -1, curses.COLOR_WHITE, -1, _B),
        title_active=(221, -1, curses.COLOR_YELLOW, -1, _B),
        header=(221, -1, curses.COLOR_YELLOW, -1, _B),
        selected=(16, 203, curses.COLOR_BLACK, curses.COLOR_RED, _B),
        row_sel=(255, 52, curses.COLOR_WHITE, curses.COLOR_RED, _B),
        row_sel_dim=(252, 236, curses.COLOR_WHITE, curses.COLOR_BLACK, _B),
        zebra_bg_256=234,
        text_even_256=254,
        text_odd_256=249,
        pk_fg_256=221,
        pk_fg_8=curses.COLOR_YELLOW,
        prim_even_256=210,
        prim_odd_256=216,
        prim_fg_8=curses.COLOR_RED,
        num_even_256=114,
        num_odd_256=150,
        num_fg_8=curses.COLOR_GREEN,
        muted_fg_256=243,
        text_sel=(16, 215, curses.COLOR_BLACK, curses.COLOR_YELLOW, 0),
        search_match=(16, 226, curses.COLOR_BLACK, curses.COLOR_YELLOW, _B),
        bracket_match=(226, 52, curses.COLOR_YELLOW, curses.COLOR_RED, _B),
        staged_ins=(114, -1, curses.COLOR_GREEN, -1, _B),
        staged_upd=(221, -1, curses.COLOR_YELLOW, -1, _B),
        staged_del=(196, -1, curses.COLOR_RED, -1, _B),
        status_bar=(254, -1, curses.COLOR_WHITE, -1, 0),
        sql_kw=(203, -1, curses.COLOR_RED, -1, _B),
        sql_str=(221, -1, curses.COLOR_YELLOW, -1, 0),
        sql_num=(215, -1, curses.COLOR_CYAN, -1, 0),
        modal_border=(215, -1, curses.COLOR_YELLOW, -1, _B),
        popup_bg=(254, 52, curses.COLOR_WHITE, curses.COLOR_RED, 0),
        popup_sel=(16, 221, curses.COLOR_BLACK, curses.COLOR_YELLOW, _B),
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
            ColorRole.BORDER_SCHEMA: _D,
            ColorRole.BORDER_SQL: _D,
            ColorRole.BORDER_GRID: _D,
            ColorRole.BORDER_INSPECTOR: _D,
            ColorRole.HOTKEY: _B | _U,
            ColorRole.TITLE: _B,
            ColorRole.TITLE_ACTIVE: _B | _U,
            ColorRole.HEADER: _B,
            ColorRole.SELECTED: _R | _B,
            ColorRole.ROW_SELECTED: _R,
            ColorRole.ROW_SELECTED_DIM: _U,
            ColorRole.ROW_EVEN: curses.A_NORMAL,
            ColorRole.ROW_ODD: _D,
            ColorRole.COL_PK_EVEN: _B,
            ColorRole.COL_PK_ODD: _B | _D,
            ColorRole.COL_PRIMARY_EVEN: _B,
            ColorRole.COL_PRIMARY_ODD: curses.A_NORMAL,
            ColorRole.COL_NUM_EVEN: curses.A_NORMAL,
            ColorRole.COL_NUM_ODD: _D,
            ColorRole.COL_NULL_EVEN: _D,
            ColorRole.COL_NULL_ODD: _D,
            ColorRole.TEXT_SELECTION: _R,
            ColorRole.SEARCH_MATCH: _R | _U,
            ColorRole.BRACKET_MATCH: _B | _U,
            ColorRole.STAGED_INSERT: _B,
            ColorRole.STAGED_UPDATE: _U | _B,
            ColorRole.STAGED_DELETE: _R | _D,
            ColorRole.STATUS_BAR: curses.A_NORMAL,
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
