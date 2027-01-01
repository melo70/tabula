"""Deterministic btop-style dashboard layout with closed shared-border junctions."""

from __future__ import annotations

from dataclasses import dataclass

from tabula.config import LayoutLimits
from tabula.core.state import PanelId
from tabula.ui.renderer import Rect, SafeRenderer
from tabula.ui.theme import ColorRole


@dataclass(frozen=True)
class LayoutJunction:
    """A single border intersection cell closed cleanly between adjacent panels."""

    y: int
    x: int
    kind: str  # t_down | t_up | t_right | t_left | cross
    adjacent_panels: tuple[PanelId, ...]


@dataclass(frozen=True)
class LayoutRects:
    """Computed rectangles and closed border junctions for all dashboard areas."""

    height: int
    width: int
    too_small: bool
    zoomed: bool
    top_bar: Rect
    bottom_bar: Rect
    left_panel: Rect
    top_right_panel: Rect
    bottom_right_panel: Rect
    zoom_rect: Rect | None = None
    junctions: tuple[LayoutJunction, ...] = ()

    def rect_for_panel(self, panel: PanelId, active_top_right: PanelId) -> Rect | None:
        """Return the rectangle assigned to ``panel``, or None if hidden behind another tab."""
        if self.too_small:
            return None
        if self.zoomed and self.zoom_rect is not None:
            return self.zoom_rect
        if panel == PanelId.SCHEMA:
            return self.left_panel
        if panel == PanelId.GRID:
            return self.bottom_right_panel
        if panel in (PanelId.SQL, PanelId.INSPECTOR):
            return self.top_right_panel if panel == active_top_right else None
        return None

    def centered_modal(self, preferred_height: int, preferred_width: int) -> Rect:
        """Compute a centered overlay rectangle clamped cleanly inside screen bounds."""
        max_h = max(3, self.height - 2)
        max_w = max(10, self.width - 4)
        h = max(3, min(preferred_height, max_h))
        w = max(10, min(preferred_width, max_w))
        y = max(0, (self.height - h) // 2)
        x = max(0, (self.width - w) // 2)
        return Rect(y=y, x=x, height=h, width=w)

    def render_junctions(
        self,
        renderer: SafeRenderer,
        *,
        active_panel: PanelId,
        modal_open: bool = False,
    ) -> None:
        """Stitch closed T/cross junction glyphs across shared borders (zero gaps)."""
        b = renderer.box
        glyph_map = {
            "t_down": b.t_down,
            "t_up": b.t_up,
            "t_right": b.t_right,
            "t_left": b.t_left,
            "cross": b.cross,
        }
        for junc in self.junctions:
            glyph = glyph_map.get(junc.kind, b.cross)
            is_active = (not modal_open) and (active_panel in junc.adjacent_panels)
            role = ColorRole.BORDER_ACTIVE if is_active else ColorRole.BORDER
            renderer.put_str(junc.y, junc.x, glyph, role=role, max_width=1)


class LayoutEngine:
    """Pure layout engine translating terminal dimensions into shared-border panel rects."""

    def __init__(self, limits: LayoutLimits | None = None) -> None:
        self._limits = limits or LayoutLimits()

    @property
    def limits(self) -> LayoutLimits:
        return self._limits

    def compute(
        self,
        height: int,
        width: int,
        zoomed_panel: PanelId | None = None,
    ) -> LayoutRects:
        """Compute btop-style shared-border rectangles and closed junctions for ``(height, width)``."""
        safe_h = max(0, height)
        safe_w = max(0, width)
        top_bar = Rect(y=0, x=0, height=1 if safe_h >= 1 else 0, width=safe_w)
        bottom_bar = Rect(
            y=max(0, safe_h - 1),
            x=0,
            height=1 if safe_h >= 2 else 0,
            width=safe_w,
        )

        too_small = safe_h < self._limits.min_height or safe_w < self._limits.min_width
        if too_small:
            empty = Rect(y=0, x=0, height=0, width=0)
            return LayoutRects(
                height=safe_h,
                width=safe_w,
                too_small=True,
                zoomed=zoomed_panel is not None,
                top_bar=top_bar,
                bottom_bar=bottom_bar,
                left_panel=empty,
                top_right_panel=empty,
                bottom_right_panel=empty,
                zoom_rect=None,
                junctions=(),
            )

        body_y = 1
        body_h = safe_h - 2
        body_bottom = body_y + body_h

        if zoomed_panel is not None:
            zoom_rect = Rect(y=body_y, x=0, height=body_h, width=safe_w)
            empty = Rect(y=0, x=0, height=0, width=0)
            return LayoutRects(
                height=safe_h,
                width=safe_w,
                too_small=False,
                zoomed=True,
                top_bar=top_bar,
                bottom_bar=bottom_bar,
                left_panel=zoom_rect if zoomed_panel == PanelId.SCHEMA else empty,
                top_right_panel=(
                    zoom_rect if zoomed_panel in (PanelId.SQL, PanelId.INSPECTOR) else empty
                ),
                bottom_right_panel=zoom_rect if zoomed_panel == PanelId.GRID else empty,
                zoom_rect=zoom_rect,
                junctions=(),
            )

        # Shared vertical divider column `split_x`:
        # left_panel occupies [0 .. split_x] inclusive (width = split_x + 1)
        # right panels occupy [split_x .. safe_w - 1] inclusive (width = safe_w - split_x)
        raw_left_w = int(round(safe_w * self._limits.left_ratio))
        max_allowed_left = max(self._limits.left_min_width, safe_w - 30)
        left_w = max(
            self._limits.left_min_width,
            min(raw_left_w, self._limits.left_max_width, max_allowed_left),
        )
        split_x = left_w - 1
        right_w = safe_w - split_x

        # Shared horizontal divider row `split_y` between top-right and bottom-right:
        # top_right occupies [body_y .. split_y] inclusive (height = top_h)
        # bottom_right occupies [split_y .. body_bottom - 1] inclusive
        raw_top_h = int(round(body_h * self._limits.top_right_ratio))
        max_top_h = max(
            self._limits.top_right_min_height,
            body_h - self._limits.bottom_right_min_height + 1,
        )
        top_right_h = max(self._limits.top_right_min_height, min(raw_top_h, max_top_h))
        split_y = body_y + top_right_h - 1
        bottom_right_h = body_bottom - split_y

        junctions = (
            LayoutJunction(
                y=body_y,
                x=split_x,
                kind="t_down",
                adjacent_panels=(PanelId.SCHEMA, PanelId.SQL, PanelId.INSPECTOR),
            ),
            LayoutJunction(
                y=body_bottom - 1,
                x=split_x,
                kind="t_up",
                adjacent_panels=(PanelId.SCHEMA, PanelId.GRID),
            ),
            LayoutJunction(
                y=split_y,
                x=split_x,
                kind="t_right",
                adjacent_panels=(PanelId.SCHEMA, PanelId.SQL, PanelId.INSPECTOR, PanelId.GRID),
            ),
            LayoutJunction(
                y=split_y,
                x=safe_w - 1,
                kind="t_left",
                adjacent_panels=(PanelId.SQL, PanelId.INSPECTOR, PanelId.GRID),
            ),
        )

        return LayoutRects(
            height=safe_h,
            width=safe_w,
            too_small=False,
            zoomed=False,
            top_bar=top_bar,
            bottom_bar=bottom_bar,
            left_panel=Rect(y=body_y, x=0, height=body_h, width=left_w),
            top_right_panel=Rect(y=body_y, x=split_x, height=top_right_h, width=right_w),
            bottom_right_panel=Rect(
                y=split_y,
                x=split_x,
                height=bottom_right_h,
                width=right_w,
            ),
            zoom_rect=None,
            junctions=junctions,
        )
