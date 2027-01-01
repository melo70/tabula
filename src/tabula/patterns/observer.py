"""Observer pattern implementation for event-driven UI and state sync."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable

from tabula.core.events import Event, EventKind


class Observer(ABC):
    """Subscriber interface receiving typed events."""

    @abstractmethod
    def on_event(self, event: Event) -> None:
        """Handle a published event."""


EventCallback = Callable[[Event], None]


class Subject:
    """Observable publisher supporting both Observer instances and callables."""

    def __init__(self) -> None:
        self._observers: dict[EventKind | None, list[Observer]] = {}
        self._callbacks: dict[EventKind | None, list[EventCallback]] = {}

    def attach(self, observer: Observer, kind: EventKind | None = None) -> None:
        """Subscribe an observer to a specific EventKind or all events (None)."""
        bucket = self._observers.setdefault(kind, [])
        if observer not in bucket:
            bucket.append(observer)

    def detach(self, observer: Observer, kind: EventKind | None = None) -> None:
        """Unsubscribe an observer."""
        if kind is None:
            for bucket in self._observers.values():
                if observer in bucket:
                    bucket.remove(observer)
        else:
            bucket = self._observers.get(kind)
            if bucket and observer in bucket:
                bucket.remove(observer)

    def subscribe(self, callback: EventCallback, kind: EventKind | None = None) -> None:
        """Subscribe a callable listener to a specific EventKind or all events."""
        bucket = self._callbacks.setdefault(kind, [])
        if callback not in bucket:
            bucket.append(callback)

    def unsubscribe(self, callback: EventCallback, kind: EventKind | None = None) -> None:
        """Unsubscribe a callable listener."""
        if kind is None:
            for bucket in self._callbacks.values():
                if callback in bucket:
                    bucket.remove(callback)
        else:
            bucket = self._callbacks.get(kind)
            if bucket and callback in bucket:
                bucket.remove(callback)

    def notify(self, event: Event) -> None:
        """Broadcast an event to matching kind subscribers and wildcard subscribers."""
        for key in (event.kind, None):
            for observer in list(self._observers.get(key, ())):
                observer.on_event(event)
            for callback in list(self._callbacks.get(key, ())):
                callback(event)
