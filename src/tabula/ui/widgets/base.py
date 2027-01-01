"""Base Widget, Composite container, and Template Method Panel abstractions."""

from __future__ import annotations

from abc import ABC, abstractmethod

from tabula.core.events import Event
from tabula.core.state import PanelId, StateStore
from tabula.patterns.observer import Observer
from tabula.ui.renderer import Rect, SafeRenderer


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
    """Template Method panel providing consistent btop-style framing and clipping."""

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
        """Title displayed on the top border (e.g. ``[1] Schema``)."""

    def right_badge(self) -> str:
        """Optional right-aligned badge displayed in the top border."""
        return ""

    def on_event(self, event: Event) -> None:
        """Hook called when StateStore broadcasts an event."""
        return None

    def render(self, renderer: SafeRenderer, rect: Rect, *, focused: bool = False) -> None:
        """Template Method: draws the panel chrome then delegates inner content."""
        if rect.height < 2 or rect.width < 4:
            return
        badge = self.right_badge()
        if self._state.zoomed_panel == self._panel_id:
            badge = f"{badge} | ZOOM" if badge else "ZOOM"
        inner = renderer.draw_titled_box(
            rect,
            self.title,
            focused=focused,
            right_badge=badge,
        )
        if not inner.is_empty:
            self._render_content(renderer, inner, focused=focused)

    @abstractmethod
    def _render_content(
        self,
        renderer: SafeRenderer,
        inner: Rect,
        *,
        focused: bool,
    ) -> None:
        """Render the panel's body inside the clipped ``inner`` rectangle."""
