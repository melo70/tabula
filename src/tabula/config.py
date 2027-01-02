"""Application configuration, persistent user preferences, and layout limits."""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any


def default_config_path() -> Path:
    """Return the XDG-compliant path to Tabula's persistent JSON config file."""
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg).expanduser() if xdg else Path.home() / ".config"
    return base / "tabula" / "config.json"


@dataclass(frozen=True)
class LayoutLimits:
    """Minimum terminal geometry and split proportions."""

    min_width: int = 60
    min_height: int = 18
    left_ratio: float = 0.25
    left_min_width: int = 20
    left_max_width: int = 40
    top_right_ratio: float = 0.44
    top_right_min_height: int = 8
    bottom_right_min_height: int = 7


@dataclass(frozen=True)
class UserPreferences:
    """Persistent user preferences serialized to ``config.json``."""

    theme: str = "btop_dark"
    editor_mode: str = "standard"  # "standard" | "vim"
    ascii_borders: bool = False
    monochrome: bool = False
    page_size: int = 50
    busy_timeout_seconds: float = 5.0
    show_internal_tables: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "theme": self.theme,
            "editor_mode": self.editor_mode,
            "ascii_borders": self.ascii_borders,
            "monochrome": self.monochrome,
            "page_size": self.page_size,
            "busy_timeout_seconds": self.busy_timeout_seconds,
            "show_internal_tables": self.show_internal_tables,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> UserPreferences:
        defaults = cls()
        theme = str(data.get("theme", defaults.theme))
        raw_mode = str(data.get("editor_mode", defaults.editor_mode)).strip().lower()
        editor_mode = raw_mode if raw_mode in ("standard", "vim") else defaults.editor_mode
        ascii_borders = bool(data.get("ascii_borders", defaults.ascii_borders))
        monochrome = bool(data.get("monochrome", defaults.monochrome))
        try:
            page_size = max(1, int(data.get("page_size", defaults.page_size)))
        except (TypeError, ValueError):
            page_size = defaults.page_size
        try:
            timeout = max(0.1, float(data.get("busy_timeout_seconds", defaults.busy_timeout_seconds)))
        except (TypeError, ValueError):
            timeout = defaults.busy_timeout_seconds
        show_internal = bool(data.get("show_internal_tables", defaults.show_internal_tables))
        return cls(
            theme=theme,
            editor_mode=editor_mode,
            ascii_borders=ascii_borders,
            monochrome=monochrome,
            page_size=page_size,
            busy_timeout_seconds=timeout,
            show_internal_tables=show_internal,
        )


class ConfigStore:
    """Loads and persists ``UserPreferences`` to a JSON file safely."""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path if path is not None else default_config_path()

    @property
    def path(self) -> Path:
        return self._path

    def load(self) -> UserPreferences:
        """Load preferences from disk, falling back to defaults on missing/corrupt files."""
        if not self._path.exists():
            return UserPreferences()
        try:
            raw = json.loads(self._path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                return UserPreferences.from_dict(raw)
        except (OSError, json.JSONDecodeError):
            pass
        return UserPreferences()

    def save(self, prefs: UserPreferences) -> None:
        """Atomically persist user preferences to disk with owner-only (0600) permissions."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(prefs.to_dict(), indent=2, sort_keys=True) + "\n"
        fd, tmp_name = tempfile.mkstemp(
            prefix=".tabula_cfg_",
            suffix=".tmp",
            dir=str(self._path.parent),
        )
        try:
            os.chmod(fd, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(payload)
            os.replace(tmp_name, self._path)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise

    def update(self, **changes: Any) -> UserPreferences:
        """Load current preferences, apply field updates, save, and return the result."""
        current = self.load()
        updated = replace(current, **changes)
        self.save(updated)
        return updated


@dataclass(frozen=True)
class AppConfig:
    """Runtime configuration for Tabula."""

    db_path: str = ":memory:"
    read_only: bool = False
    theme: str = "btop_dark"
    editor_mode: str = "standard"  # "standard" | "vim"
    ascii_borders: bool = False
    monochrome: bool = False
    page_size: int = 50
    busy_timeout_seconds: float = 5.0
    max_undo_depth: int = 100
    max_query_history: int = 200
    show_internal_tables: bool = False
    max_col_width: int = 36
    min_col_width: int = 6
    config_path: Path | None = None
    layout: LayoutLimits = field(default_factory=LayoutLimits)
