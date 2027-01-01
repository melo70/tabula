"""Application configuration, limits, themes, and keybinding defaults."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class LayoutLimits:
    """Minimum terminal geometry and split proportions."""

    min_width: int = 60
    min_height: int = 18
    left_ratio: float = 0.25
    left_min_width: int = 20
    left_max_width: int = 40
    top_right_ratio: float = 0.42
    top_right_min_height: int = 7
    bottom_right_min_height: int = 7


@dataclass(frozen=True)
class AppConfig:
    """Runtime configuration for Tabula."""

    db_path: str = ":memory:"
    read_only: bool = False
    ascii_borders: bool = False
    monochrome: bool = False
    page_size: int = 50
    busy_timeout_seconds: float = 5.0
    max_undo_depth: int = 100
    max_query_history: int = 200
    show_internal_tables: bool = False
    max_col_width: int = 36
    min_col_width: int = 6
    layout: LayoutLimits = field(default_factory=LayoutLimits)
