"""Base Widget, Composite container, and btop Template Method Panel abstractions."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Sequence

from tabula.core.events import Event
from tabula.core.state import PanelId, StateStore
from tabula.patterns.observer import Observer
from tabula.ui.renderer import BorderPill, Rect, SafeRenderer
from tabula.ui.theme import ColorRole


class Widget(ABC):
    """Minimal drawable UI component."""

    @abstractmethod
    def render(self, renderer: SafeRenderer, rect: Rect, *, focused: bool = False) -> None:
        """Draw the widget inside ``rect`` using ``renderer``."""


class CompositeWidget(Widget):
    """Composite container delegating rendering to registered child widgets."""

    def __init__(self) -> None:
        self._children: list[tuple[Widget, Rect, bool]] = []

    def clear_children(self) -> None:
        self._children.clear()

    def add_child(self, widget: Widget, rect: Rect, *, focused: bool = False) -> None:
        self._children.append((widget, rect, focused))

    def render(self, renderer: SafeRenderer, rect: Rect, *, focused: bool = False) -> None:
        for widget, child_rect, child_focused in self._children:
            if not child_rect.is_empty:
                widget.render(renderer, child_rect, focused=child_focused)


class Panel(Widget, Observer):
    """Template Method panel rendering an independent btop-styled rounded card."""

    def __init__(self, panel_id: PanelId, state: StateStore) -> None:
        self._panel_id = panel_id
        self._state = state
        self._state.attach(self)

    @property
    def panel_id(self) -> PanelId:
        return self._panel_id

    @property
    @abstractmethod
    def title(self) -> str:
        """Fallback title string for this panel."""

    def card_border_role(self) -> ColorRole:
        """Distinct per-card border color role (like btop's cpu/mem/net/proc cards)."""
        return {
            PanelId.SCHEMA: ColorRole.BORDER_SCHEMA,
            PanelId.SQL: ColorRole.BORDER_SQL,
            PanelId.GRID: ColorRole.BORDER_GRID,
            PanelId.INSPECTOR: ColorRole.BORDER_INSPECTOR,
        }.get(self._panel_id, ColorRole.BORDER)

    def top_left_pills(self) -> Sequence[BorderPill]:
        """btop-style ┐hotkey label┌ pills on the card's top-left border."""
        return (BorderPill(hotkey="", label=self.title, active=True),)

    def top_right_pills(self) -> Sequence[BorderPill]:
        """btop-style ┐badge┌ pills on the card's top-right border."""
        badge = self.right_badge()
        return (BorderPill(hotkey="", label=badge, active=False),) if badge else ()

    def bottom_left_pills(self) -> Sequence[BorderPill]:
        """btop-style ┘hotkey action└ pills on the card's bottom-left border."""
        return ()

    def bottom_right_pills(self) -> Sequence[BorderPill]:
        """btop-style ┘counter└ pill on the card's bottom-right border."""
        return ()

    def scrollbar_metrics(self, inner_height: int) -> tuple[int, int, int] | None:
        """Optional ``(scroll_offset, visible_rows, total_rows)`` for right-border scrollbar."""
        return None

    def right_badge(self) -> str:
        """Optional right-aligned badge string."""
        return ""

    def on_event(self, event: Event) -> None:
        """Hook called when StateStore broadcasts an event."""
        return None

    def render(self, renderer: SafeRenderer, rect: Rect, *, focused: bool = False) -> None:
        """Template Method: draws the independent btop card chrome, content, and scrollbar."""
        if rect.height < 2 or rect.width < 4:
            return

        top_right = list(self.top_right_pills())
        if self._state.zoomed_panel == self._panel_id:
            top_right.append(BorderPill(hotkey="z", label=" zoom", active=True))

        inner = renderer.draw_btop_card(
            rect,
            top_left=self.top_left_pills(),
            top_right=top_right,
            bottom_left=self.bottom_left_pills(),
            bottom_right=self.bottom_right_pills(),
            focused=focused,
            border_role=self.card_border_role(),
        )
        if not inner.is_empty:
            self._render_content(renderer, inner, focused=focused)
            metrics = self.scrollbar_metrics(inner.height)
            if metrics is not None:
                scroll, visible, total = metrics
                frame_role = ColorRole.BORDER_ACTIVE if focused else self.card_border_role()
                renderer.draw_scrollbar(
                    rect,
                    scroll=scroll,
                    visible=visible,
                    total=total,
                    role=frame_role,
                    thumb_role=ColorRole.HOTKEY if focused else frame_role,
                )

    @abstractmethod
    def _render_content(
        self,
        renderer: SafeRenderer,
        inner: Rect,
        *,
        focused: bool,
    ) -> None:
        """Render the panel's body inside the clipped ``inner`` rectangle."""
