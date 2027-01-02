"""Application configuration, commented TOML/JSON persistent preferences, and layout limits."""

from __future__ import annotations

import json
import os
import tempfile
import tomllib
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any


def default_config_path() -> Path:
    """Return the XDG-compliant path to Tabula's persistent TOML config file."""
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg).expanduser() if xdg else Path.home() / ".config"
    return base / "tabula" / "config.toml"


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
class ConfigFieldSpec:
    """Metadata describing one user-configurable option for commented TOML generation."""

    section: str
    key: str
    description: str


CONFIG_SECTION_HEADERS: tuple[tuple[str, str], ...] = (
    ("ui", "Interfaccia, colori e grafica btop / UI, colors, and btop rendering"),
    ("editor", "Editor SQL [2] sql (modalita NORMAL/VIM, cronologia, limiti file)"),
    ("database", "Connessione SQLite, sicurezza PRAGMA e Data Grid [3] grid"),
    ("export", "Esportazione dati (CSV, TSV, JSON, SQL)"),
    ("layout", "Proporzioni e dimensioni minime della dashboard"),
)

CONFIG_FIELD_SPECS: tuple[ConfigFieldSpec, ...] = (
    # [ui]
    ConfigFieldSpec(
        "ui",
        "theme",
        "Tema colore (23 temi: btop_dark, dracula, nord, gruvbox, monokai, tokyo_night, ...) | CLI: -t/--theme | TUI: T",
    ),
    ConfigFieldSpec(
        "ui",
        "ascii_borders",
        "Usa bordi ASCII (+ - |) invece dei bordi arrotondati Unicode btop | CLI: --ascii",
    ),
    ConfigFieldSpec(
        "ui",
        "monochrome",
        "Disabilita i colori curses usando solo attributi monocromatici | CLI: --monochrome",
    ),
    ConfigFieldSpec(
        "ui",
        "max_col_width",
        "Larghezza massima (caratteri) di ogni colonna nella Data Grid (12..120)",
    ),
    ConfigFieldSpec(
        "ui",
        "min_col_width",
        "Larghezza minima (caratteri) di ogni colonna nella Data Grid (4..24)",
    ),
    # [editor]
    ConfigFieldSpec(
        "editor",
        "editor_mode",
        "Modalita iniziale editor SQL: \"standard\" (NORMAL/Notepad++) o \"vim\" | CLI: --editor-mode / --vim | TUI: F9",
    ),
    ConfigFieldSpec(
        "editor",
        "max_query_history",
        "Numero massimo di query conservate nella cronologia di sessione | TUI: Alt+P / Alt+N",
    ),
    ConfigFieldSpec(
        "editor",
        "max_sql_file_mb",
        "Dimensione massima (MB) per l'apertura sicura di file .sql | TUI: Ctrl+O / :e",
    ),
    # [database]
    ConfigFieldSpec(
        "database",
        "read_only",
        "Apri sempre il database in modalita rigorosa sola lettura (authorizer + mode=ro) | CLI: -r/--read-only",
    ),
    ConfigFieldSpec(
        "database",
        "page_size",
        "Numero di righe caricate per pagina nella Data Grid | CLI: --page-size",
    ),
    ConfigFieldSpec(
        "database",
        "busy_timeout_seconds",
        "Timeout di attesa SQLite in secondi su database bloccato/occupato | CLI: --timeout",
    ),
    ConfigFieldSpec(
        "database",
        "show_internal_tables",
        "Mostra oggetti interni sqlite_* nello Schema Tree | CLI: --show-internal | TUI: i",
    ),
    ConfigFieldSpec(
        "database",
        "foreign_keys",
        "Abilita PRAGMA foreign_keys = ON per garantire l'integrita referenziale | CLI: --no-foreign-keys",
    ),
    ConfigFieldSpec(
        "database",
        "trusted_schema",
        "PRAGMA trusted_schema (false consigliato per sicurezza contro DB non fidati)",
    ),
    ConfigFieldSpec(
        "database",
        "max_query_rows",
        "Limite massimo righe restituite da execute_sql() per prevenire OOM | CLI: --max-rows",
    ),
    ConfigFieldSpec(
        "database",
        "max_undo_depth",
        "Profondita massima dello stack Undo/Redo per le modifiche in staging | TUI: u / U",
    ),
    # [export]
    ConfigFieldSpec(
        "export",
        "sanitize_csv_formulas",
        "Neutralizza formule (=, +, -, @) negli export CSV/TSV (difesa CWE-1236) | CLI: --raw-csv",
    ),
    # [layout]
    ConfigFieldSpec(
        "layout",
        "min_width",
        "Larghezza minima terminale (colonne) prima del fallback degradato",
    ),
    ConfigFieldSpec(
        "layout",
        "min_height",
        "Altezza minima terminale (righe) prima del fallback degradato",
    ),
    ConfigFieldSpec(
        "layout",
        "left_ratio",
        "Proporzione larghezza pannello [1] schema rispetto al terminale (0.15..0.50)",
    ),
    ConfigFieldSpec(
        "layout",
        "top_right_ratio",
        "Proporzione altezza pannello [2] sql / [4] inspector rispetto al corpo (0.20..0.75)",
    ),
)

_ALL_CONFIG_KEYS: frozenset[str] = frozenset(spec.key for spec in CONFIG_FIELD_SPECS)


@dataclass(frozen=True)
class UserPreferences:
    """Persistent user preferences serialized to ``config.toml`` (or legacy ``config.json``)."""

    # [ui]
    theme: str = "btop_dark"
    ascii_borders: bool = False
    monochrome: bool = False
    max_col_width: int = 36
    min_col_width: int = 6
    # [editor]
    editor_mode: str = "standard"  # "standard" | "vim"
    max_query_history: int = 200
    max_sql_file_mb: int = 5
    # [database]
    read_only: bool = False
    page_size: int = 50
    busy_timeout_seconds: float = 5.0
    show_internal_tables: bool = False
    foreign_keys: bool = True
    trusted_schema: bool = False
    max_query_rows: int = 10_000
    max_undo_depth: int = 100
    # [export]
    sanitize_csv_formulas: bool = True
    # [layout]
    min_width: int = 60
    min_height: int = 18
    left_ratio: float = 0.25
    top_right_ratio: float = 0.44

    def to_dict(self) -> dict[str, Any]:
        return {
            "theme": self.theme,
            "ascii_borders": self.ascii_borders,
            "monochrome": self.monochrome,
            "max_col_width": self.max_col_width,
            "min_col_width": self.min_col_width,
            "editor_mode": self.editor_mode,
            "max_query_history": self.max_query_history,
            "max_sql_file_mb": self.max_sql_file_mb,
            "read_only": self.read_only,
            "page_size": self.page_size,
            "busy_timeout_seconds": self.busy_timeout_seconds,
            "show_internal_tables": self.show_internal_tables,
            "foreign_keys": self.foreign_keys,
            "trusted_schema": self.trusted_schema,
            "max_query_rows": self.max_query_rows,
            "max_undo_depth": self.max_undo_depth,
            "sanitize_csv_formulas": self.sanitize_csv_formulas,
            "min_width": self.min_width,
            "min_height": self.min_height,
            "left_ratio": self.left_ratio,
            "top_right_ratio": self.top_right_ratio,
        }

    def to_layout_limits(self) -> LayoutLimits:
        return LayoutLimits(
            min_width=self.min_width,
            min_height=self.min_height,
            left_ratio=self.left_ratio,
            top_right_ratio=self.top_right_ratio,
        )

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> UserPreferences:
        defaults = cls()

        def _int(key: str, lo: int, hi: int, default: int) -> int:
            try:
                return max(lo, min(hi, int(data.get(key, default))))
            except (TypeError, ValueError):
                return default

        def _float(key: str, lo: float, hi: float, default: float) -> float:
            try:
                val = float(data.get(key, default))
                return max(lo, min(hi, val))
            except (TypeError, ValueError):
                return default

        def _bool(key: str, default: bool) -> bool:
            val = data.get(key, default)
            return val if isinstance(val, bool) else bool(val)

        theme = str(data.get("theme", defaults.theme)).strip() or defaults.theme
        raw_mode = str(data.get("editor_mode", defaults.editor_mode)).strip().lower()
        editor_mode = raw_mode if raw_mode in ("standard", "vim") else defaults.editor_mode

        min_col = _int("min_col_width", 4, 24, defaults.min_col_width)
        max_col = max(min_col, _int("max_col_width", 12, 120, defaults.max_col_width))

        return cls(
            theme=theme,
            ascii_borders=_bool("ascii_borders", defaults.ascii_borders),
            monochrome=_bool("monochrome", defaults.monochrome),
            max_col_width=max_col,
            min_col_width=min_col,
            editor_mode=editor_mode,
            max_query_history=_int("max_query_history", 10, 2000, defaults.max_query_history),
            max_sql_file_mb=_int("max_sql_file_mb", 1, 100, defaults.max_sql_file_mb),
            read_only=_bool("read_only", defaults.read_only),
            page_size=_int("page_size", 1, 5000, defaults.page_size),
            busy_timeout_seconds=_float("busy_timeout_seconds", 0.1, 120.0, defaults.busy_timeout_seconds),
            show_internal_tables=_bool("show_internal_tables", defaults.show_internal_tables),
            foreign_keys=_bool("foreign_keys", defaults.foreign_keys),
            trusted_schema=_bool("trusted_schema", defaults.trusted_schema),
            max_query_rows=_int("max_query_rows", 100, 1_000_000, defaults.max_query_rows),
            max_undo_depth=_int("max_undo_depth", 10, 1000, defaults.max_undo_depth),
            sanitize_csv_formulas=_bool("sanitize_csv_formulas", defaults.sanitize_csv_formulas),
            min_width=_int("min_width", 40, 200, defaults.min_width),
            min_height=_int("min_height", 12, 80, defaults.min_height),
            left_ratio=_float("left_ratio", 0.15, 0.50, defaults.left_ratio),
            top_right_ratio=_float("top_right_ratio", 0.20, 0.75, defaults.top_right_ratio),
        )


def _format_toml_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return f"{value:g}" if "." in f"{value:g}" else f"{value:.1f}"
    escaped = str(value).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _flatten_config_dict(raw: dict[str, Any]) -> tuple[dict[str, Any], set[str]]:
    """Flatten sectioned TOML or flat JSON config into ``(flat_values, explicit_keys)``."""
    flat: dict[str, Any] = {}
    explicit: set[str] = set()
    for key, val in raw.items():
        if isinstance(val, dict):
            for sub_key, sub_val in val.items():
                if sub_key in _ALL_CONFIG_KEYS:
                    flat[sub_key] = sub_val
                    explicit.add(sub_key)
        elif key in _ALL_CONFIG_KEYS:
            flat[key] = val
            explicit.add(key)
    return flat, explicit


def render_commented_toml(
    prefs: UserPreferences,
    *,
    explicit_keys: set[str] | frozenset[str] | None = None,
) -> str:
    """Render a complete TOML configuration file.

    Explicitly chosen (or non-default) options are written uncommented; all remaining
    options are written commented out with a concise description of their purpose.
    """
    defaults = UserPreferences().to_dict()
    values = prefs.to_dict()
    active_keys: set[str] = set(explicit_keys or ())
    for key, val in values.items():
        if val != defaults[key]:
            active_keys.add(key)

    lines: list[str] = [
        "# =============================================================================",
        "# Tabula — File di Configurazione (TOML)",
        "# =============================================================================",
        "# I parametri scelti dall'utente sono attivi (decommentati).",
        "# Tutti i parametri non scelti sono commentati con '#' e descritti qui sotto:",
        "# decommenta una riga (e la sua sezione [sezione]) per personalizzarla.",
        "# I flag passati da riga di comando (CLI) hanno sempre priorita su questo file.",
        "# Genera questo file in qualsiasi momento con: tabula --init-config",
        "# =============================================================================",
        "",
    ]

    for section_name, section_desc in CONFIG_SECTION_HEADERS:
        specs = [s for s in CONFIG_FIELD_SPECS if s.section == section_name]
        section_active = any(s.key in active_keys for s in specs)
        lines.append(f"# --- {section_desc} ---")
        lines.append(f"[{section_name}]" if section_active else f"# [{section_name}]")
        lines.append("")
        for spec in specs:
            lines.append(f"# {spec.description}")
            formatted = _format_toml_value(values[spec.key])
            if spec.key in active_keys:
                lines.append(f"{spec.key} = {formatted}")
            else:
                lines.append(f"# {spec.key} = {formatted}")
            lines.append("")

    return "\n".join(lines).rstrip() + "\n"


class ConfigStore:
    """Loads and persists ``UserPreferences`` to TOML (default) or JSON (legacy) safely."""

    def __init__(self, path: Path | str | None = None) -> None:
        self._path = Path(path) if path is not None else default_config_path()

    @property
    def path(self) -> Path:
        return self._path

    @property
    def is_json(self) -> bool:
        return self._path.suffix.lower() == ".json"

    def _legacy_json_fallback(self) -> Path | None:
        if self.is_json or self._path.exists():
            return None
        candidate = self._path.with_suffix(".json")
        return candidate if candidate.is_file() else None

    def load_with_explicit(self) -> tuple[UserPreferences, set[str]]:
        """Load preferences and return ``(prefs, explicitly_configured_keys)``."""
        target = self._path
        if not target.exists():
            legacy = self._legacy_json_fallback()
            if legacy is None:
                return UserPreferences(), set()
            target = legacy

        try:
            text = target.read_text(encoding="utf-8")
            if target.suffix.lower() == ".json":
                raw = json.loads(text)
            else:
                raw = tomllib.loads(text)
            if isinstance(raw, dict):
                flat, explicit = _flatten_config_dict(raw)
                return UserPreferences.from_dict(flat), explicit
        except (OSError, json.JSONDecodeError, tomllib.TOMLDecodeError):
            pass
        return UserPreferences(), set()

    def load(self) -> UserPreferences:
        """Load preferences from disk, falling back to defaults on missing/corrupt files."""
        prefs, _ = self.load_with_explicit()
        return prefs

    def save(
        self,
        prefs: UserPreferences,
        *,
        explicit_keys: set[str] | frozenset[str] | None = None,
    ) -> None:
        """Atomically persist user preferences to disk with owner-only (0600) permissions."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        if self.is_json:
            payload = json.dumps(prefs.to_dict(), indent=2, sort_keys=True) + "\n"
        else:
            payload = render_commented_toml(prefs, explicit_keys=explicit_keys)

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

    def init_template(self, *, overwrite: bool = False) -> bool:
        """Write a fully documented config file with all default options commented out.

        Returns True if the file was created/written, False if it already existed and ``overwrite=False``.
        """
        if self._path.exists() and not overwrite:
            return False
        self.save(UserPreferences(), explicit_keys=frozenset())
        return True

    def update(self, **changes: Any) -> UserPreferences:
        """Load current preferences, apply updates, mark updated keys active, and save."""
        current, explicit = self.load_with_explicit()
        updated = replace(current, **changes)
        new_explicit = set(explicit) | {k for k in changes if k in _ALL_CONFIG_KEYS}
        self.save(updated, explicit_keys=new_explicit)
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
    foreign_keys: bool = True
    trusted_schema: bool = False
    max_query_rows: int = 10_000
    max_undo_depth: int = 100
    max_query_history: int = 200
    max_sql_file_mb: int = 5
    show_internal_tables: bool = False
    sanitize_csv_formulas: bool = True
    max_col_width: int = 36
    min_col_width: int = 6
    config_path: Path | None = None
    layout: LayoutLimits = field(default_factory=LayoutLimits)
