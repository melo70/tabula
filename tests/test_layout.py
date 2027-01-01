"""Unit tests for deterministic btop shared-border LayoutEngine and SafeRenderer clipping."""

from __future__ import annotations

from tabula.config import LayoutLimits
from tabula.core.state import PanelId
from tabula.ui.layout import LayoutEngine
from tabula.ui.renderer import MemoryWindow, Rect, SafeRenderer
from tabula.ui.theme import Theme


def test_layout_btop_shared_borders_and_closed_junctions() -> None:
    engine = LayoutEngine(LayoutLimits())
    rects = engine.compute(height=40, width=120, zoomed_panel=None)

    assert rects.too_small is False
    assert rects.zoomed is False
    assert rects.top_bar == Rect(0, 0, 1, 120)
    assert rects.bottom_bar == Rect(39, 0, 1, 120)

    # Left & right panels share the exact single-column vertical divider (zero gap!)
    assert rects.left_panel.x == 0
    assert rects.left_panel.right - 1 == rects.top_right_panel.x
    assert rects.top_right_panel.right == 120

    # Top-right & bottom-right panels share the exact single-row horizontal divider
    assert rects.top_right_panel.y == 1
    assert rects.top_right_panel.bottom - 1 == rects.bottom_right_panel.y
    assert rects.bottom_right_panel.bottom == 39
    assert rects.left_panel.height == 38

    # Interior areas never overlap
    assert rects.left_panel.inner().right <= rects.top_right_panel.inner().x
    assert rects.top_right_panel.inner().bottom <= rects.bottom_right_panel.inner().y

    # Exactly 4 closed junctions: t_down, t_up, t_right, t_left
    assert {j.kind for j in rects.junctions} == {"t_down", "t_up", "t_right", "t_left"}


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
    assert rects.junctions == ()


def test_safe_renderer_rounded_btop_boxes_and_edge_clipping() -> None:
    win = MemoryWindow(height=5, width=16)
    renderer = SafeRenderer(win, Theme(monochrome=True), ascii_borders=False)

    # Out-of-bounds and bottom-right corner writes must not raise curses.error
    renderer.put_str(-1, 0, "negative row")
    renderer.put_str(99, 0, "past bottom")
    renderer.put_str(0, -3, "abcdefg", max_width=20)
    renderer.put_str(4, 0, "0123456789ABCDEF")
    renderer.draw_titled_box(Rect(0, 0, 4, 16), "[1] Schema", focused=True, right_badge="9")
    renderer.draw_closed_h_divider(2, 0, 16, cross_xs=[5])

    rendered = win.render_text()
    assert "╭" in rendered and "╮" in rendered
    assert "╰" in rendered and "╯" in rendered
    assert "├" in rendered and "┼" in rendered and "┤" in rendered
    assert renderer.clip("hello\nworld", 6) == "hello…"
    assert renderer.clip("hi", 0) == ""
