"""Unit tests for deterministic LayoutEngine calculations and SafeRenderer clipping."""

from __future__ import annotations

from tabula.config import LayoutLimits
from tabula.core.state import PanelId
from tabula.ui.layout import LayoutEngine
from tabula.ui.renderer import MemoryWindow, Rect, SafeRenderer
from tabula.ui.theme import ColorRole, Theme


def test_layout_normal_dashboard_non_overlapping_and_fills_terminal() -> None:
    engine = LayoutEngine(LayoutLimits())
    rects = engine.compute(height=40, width=120, zoomed_panel=None)

    assert rects.too_small is False
    assert rects.zoomed is False
    assert rects.top_bar == Rect(0, 0, 1, 120)
    assert rects.bottom_bar == Rect(39, 0, 1, 120)

    # Left + right span entire width without overlap
    assert rects.left_panel.x == 0
    assert rects.left_panel.right == rects.top_right_panel.x
    assert rects.left_panel.width + rects.top_right_panel.width == 120

    # Top-right + bottom-right span entire body height without overlap
    assert rects.top_right_panel.y == 1
    assert rects.top_right_panel.bottom == rects.bottom_right_panel.y
    assert rects.top_right_panel.height + rects.bottom_right_panel.height == 38
    assert rects.left_panel.height == 38


def test_layout_too_small_returns_safe_fallback() -> None:
    engine = LayoutEngine(LayoutLimits(min_width=60, min_height=18))
    small_w = engine.compute(height=30, width=50)
    assert small_w.too_small is True
    assert small_w.left_panel.is_empty

    small_h = engine.compute(height=12, width=100)
    assert small_h.too_small is True

    tiny = engine.compute(height=1, width=1)
    assert tiny.too_small is True
    assert tiny.top_bar.height == 1
    assert tiny.bottom_bar.height == 0


def test_layout_zoom_mode_expands_active_panel_to_full_body() -> None:
    engine = LayoutEngine()
    rects = engine.compute(height=30, width=100, zoomed_panel=PanelId.GRID)

    assert rects.too_small is False
    assert rects.zoomed is True
    assert rects.zoom_rect == Rect(1, 0, 28, 100)
    assert rects.bottom_right_panel == Rect(1, 0, 28, 100)
    assert rects.left_panel.is_empty
    assert rects.top_right_panel.is_empty


def test_safe_renderer_clips_and_never_raises_on_tiny_or_edge_writes() -> None:
    win = MemoryWindow(height=5, width=12)
    renderer = SafeRenderer(win, Theme(monochrome=True), ascii_borders=True)

    # Out-of-bounds and bottom-right corner writes must not raise curses.error
    renderer.put_str(-1, 0, "negative row")
    renderer.put_str(99, 0, "past bottom")
    renderer.put_str(0, -3, "abcdefg", max_width=20)
    renderer.put_str(4, 0, "0123456789ABCDEF")  # hits bottom-right corner guard
    renderer.draw_titled_box(Rect(0, 0, 5, 12), "[1] Schema", focused=True, right_badge="99")

    rendered = win.render_text()
    assert "+-" in rendered
    assert renderer.clip("hello\nworld", 6) == "hello~"
    assert renderer.clip("hi", 0) == ""
