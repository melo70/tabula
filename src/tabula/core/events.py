"""Typed domain and UI events for decoupled panel synchronization."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, auto


class EventKind(Enum):
    """Discriminator for application events."""

    KEY_INPUT = auto()
    RESIZE = auto()
    PANEL_FOCUS = auto()
    TABLE_SELECTED = auto()
    SCHEMA_CHANGED = auto()
    TRANSACTION_CHANGED = auto()
    QUERY_EXECUTED = auto()
    GRID_CHANGED = auto()
    NOTIFICATION = auto()


@dataclass(frozen=True)
class Event:
    """Base typed event."""

    kind: EventKind = field(init=False)


@dataclass(frozen=True)
class KeyInputEvent(Event):
    """Raw curses key event."""

    key: int
    kind: EventKind = field(default=EventKind.KEY_INPUT, init=False)


@dataclass(frozen=True)
class ResizeEvent(Event):
    """Terminal resize event."""

    height: int
    width: int
    kind: EventKind = field(default=EventKind.RESIZE, init=False)


@dataclass(frozen=True)
class PanelFocusEvent(Event):
    """Active panel or zoom state changed."""

    panel_id: str
    zoomed: bool
    kind: EventKind = field(default=EventKind.PANEL_FOCUS, init=False)


@dataclass(frozen=True)
class TableSelectedEvent(Event):
    """Selected schema object changed."""

    object_name: str
    object_type: str
    kind: EventKind = field(default=EventKind.TABLE_SELECTED, init=False)


@dataclass(frozen=True)
class SchemaChangedEvent(Event):
    """Database schema was refreshed or altered by DDL."""

    reason: str = ""
    kind: EventKind = field(default=EventKind.SCHEMA_CHANGED, init=False)


@dataclass(frozen=True)
class TransactionChangedEvent(Event):
    """Staging buffer mutated, committed, or rolled back."""

    staged_count: int
    action: str
    kind: EventKind = field(default=EventKind.TRANSACTION_CHANGED, init=False)


@dataclass(frozen=True)
class QueryExecutedEvent(Event):
    """A SQL query completed execution."""

    statement_kind: str
    row_count: int
    elapsed_ms: float
    kind: EventKind = field(default=EventKind.QUERY_EXECUTED, init=False)


@dataclass(frozen=True)
class GridChangedEvent(Event):
    """Data grid page, filter, or sort changed."""

    table_name: str | None
    kind: EventKind = field(default=EventKind.GRID_CHANGED, init=False)


@dataclass(frozen=True)
class NotificationEvent(Event):
    """Transient status bar notification."""

    message: str
    level: str = "info"  # info | warn | error | success
    kind: EventKind = field(default=EventKind.NOTIFICATION, init=False)
