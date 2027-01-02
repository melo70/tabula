"""Low-level SQLite connection wrapper, identifier quoting, and PRAGMA helpers."""

from __future__ import annotations

import math
import sqlite3
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit


class SQLiteError(Exception):
    """Base error raised by Tabula's SQLite layer."""


class DatabaseLockedError(SQLiteError):
    """Raised when SQLite reports a locked or busy database."""


class ReadOnlyDatabaseError(SQLiteError):
    """Raised when a mutating operation is attempted on a read-only connection."""


def quote_ident(identifier: str) -> str:
    """Safely quote a SQLite identifier (table, column, index, trigger name)."""
    if "\x00" in identifier:
        raise ValueError("SQLite identifier must not contain NUL bytes.")
    return '"' + identifier.replace('"', '""') + '"'


def format_sql_literal(value: Any) -> str:
    """Format a Python value as a lossless SQLite SQL literal for preview/export purposes."""
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, float):
        if math.isnan(value):
            return "NULL"
        if math.isinf(value):
            return "9e999" if value > 0 else "-9e999"
        return repr(value)
    if isinstance(value, int):
        return str(value)
    if isinstance(value, (bytes, bytearray, memoryview)):
        hex_str = bytes(value).hex().upper()
        return f"X'{hex_str}'"
    raw = str(value)
    # SQLite's C parser truncates quoted text literals at NUL bytes; emit hex CAST instead.
    if "\x00" in raw:
        hex_str = raw.encode("utf-8").hex().upper()
        return f"CAST(X'{hex_str}' AS TEXT)"
    text = raw.replace("'", "''")
    return f"'{text}'"


_RO_ARG_PRAGMAS = frozenset(
    {
        "table_info",
        "table_xinfo",
        "index_list",
        "index_info",
        "index_xinfo",
        "foreign_key_list",
        "foreign_key_check",
    }
)
_RO_NOARG_PRAGMAS = frozenset(
    {
        "integrity_check",
        "quick_check",
        "page_count",
        "page_size",
        "journal_mode",
        "foreign_keys",
        "query_only",
        "trusted_schema",
        "busy_timeout",
        "encoding",
        "user_version",
        "schema_version",
        "compile_options",
        "database_list",
    }
)
_RO_ALLOWED_ACTIONS = frozenset(
    code
    for code in (
        sqlite3.SQLITE_SELECT,
        sqlite3.SQLITE_READ,
        sqlite3.SQLITE_FUNCTION,
        getattr(sqlite3, "SQLITE_RECURSIVE", None),
    )
    if code is not None
)


def _read_only_authorizer(
    action: int,
    arg1: str | None,
    arg2: str | None,
    _dbname: str | None,
    _source: str | None,
) -> int:
    """Strict SQLite authorizer blocking writes, DDL, ATTACH, and mutating PRAGMAs in RO mode."""
    if action in _RO_ALLOWED_ACTIONS:
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_PRAGMA and arg1 is not None:
        name = arg1.lower()
        if name in _RO_ARG_PRAGMAS:
            return sqlite3.SQLITE_OK
        if name in _RO_NOARG_PRAGMAS and arg2 is None:
            return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def _enforce_readonly_uri(db_uri: str) -> str:
    """Ensure any SQLite ``file:`` URI opened in read-only mode carries ``mode=ro``."""
    parts = urlsplit(db_uri)
    params = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k.lower() != "mode"]
    params.append(("mode", "ro"))
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(params), parts.fragment))


def _wrap_sqlite_error(exc: sqlite3.Error) -> SQLiteError:
    msg = str(exc)
    lower = msg.lower()
    if "locked" in lower or "busy" in lower:
        return DatabaseLockedError(f"Database is locked/busy: {msg}")
    if "readonly" in lower or "read-only" in lower or "query_only" in lower or "not authorized" in lower:
        return ReadOnlyDatabaseError(f"Database is read-only: {msg}")
    return SQLiteError(msg)


@dataclass(frozen=True)
class DbMetrics:
    """Lightweight SQLite database metadata for status display."""

    sqlite_version: str
    page_count: int
    page_size: int
    journal_mode: str
    foreign_keys: bool

    @property
    def size_bytes(self) -> int:
        return self.page_count * self.page_size

    @property
    def size_human(self) -> str:
        size = float(self.size_bytes)
        for unit in ("B", "KB", "MB", "GB"):
            if size < 1024.0 or unit == "GB":
                return f"{size:.0f}{unit}" if unit == "B" else f"{size:.1f}{unit}"
            size /= 1024.0
        return f"{size:.1f}GB"


class SQLiteConnection:
    """Safe wrapper over ``sqlite3.Connection`` with explicit transactions and PRAGMA helpers."""

    def __init__(
        self,
        db_path: str = ":memory:",
        *,
        read_only: bool = False,
        timeout: float = 5.0,
        foreign_keys: bool = True,
        trusted_schema: bool = False,
    ) -> None:
        self._db_path = db_path
        self._read_only = read_only
        self._timeout = timeout
        self._conn = self._open_connection(
            db_path,
            read_only=read_only,
            timeout=timeout,
            foreign_keys=foreign_keys,
            trusted_schema=trusted_schema,
        )

    @staticmethod
    def _open_connection(
        db_path: str,
        *,
        read_only: bool,
        timeout: float,
        foreign_keys: bool = True,
        trusted_schema: bool = False,
    ) -> sqlite3.Connection:
        try:
            is_uri = db_path.startswith("file:")
            if read_only and db_path != ":memory:":
                if is_uri:
                    uri = _enforce_readonly_uri(db_path)
                else:
                    resolved = Path(db_path).expanduser().resolve()
                    if not resolved.exists():
                        raise SQLiteError(f"Database file not found: {resolved}")
                    uri = f"file:{quote(str(resolved))}?mode=ro"
                conn = sqlite3.connect(uri, uri=True, timeout=timeout, isolation_level=None)
            else:
                conn = sqlite3.connect(
                    db_path,
                    uri=is_uri,
                    timeout=timeout,
                    isolation_level=None,
                )
            conn.row_factory = sqlite3.Row
            busy_ms = max(0, int(timeout * 1000))
            conn.execute(f"PRAGMA busy_timeout = {busy_ms}")
            # Harden against hostile schemas and enforce referential integrity by default
            try:
                conn.execute(f"PRAGMA trusted_schema = {'ON' if trusted_schema else 'OFF'}")
            except sqlite3.Error:
                pass
            conn.execute(f"PRAGMA foreign_keys = {'ON' if foreign_keys else 'OFF'}")
            if read_only:
                conn.execute("PRAGMA query_only = ON")
                conn.set_authorizer(_read_only_authorizer)
            return conn
        except sqlite3.Error as exc:
            raise _wrap_sqlite_error(exc) from exc

    @property
    def db_path(self) -> str:
        return self._db_path

    @property
    def read_only(self) -> bool:
        return self._read_only

    @property
    def in_transaction(self) -> bool:
        return bool(self._conn.in_transaction)

    @contextmanager
    def query_step_limit(self, max_steps: int = 500_000, *, stride: int = 10_000) -> Iterator[None]:
        """Interrupt runaway SQLite VM queries (e.g. malicious recursive views) after ``max_steps``."""
        ticks = 0
        limit_ticks = max(1, max_steps // max(1, stride))

        def _handler() -> int:
            nonlocal ticks
            ticks += 1
            return 1 if ticks > limit_ticks else 0

        self._conn.set_progress_handler(_handler, max(1, stride))
        try:
            yield
        finally:
            self._conn.set_progress_handler(None, 0)

    def execute(self, sql: str, params: Sequence[Any] = ()) -> sqlite3.Cursor:
        """Execute a single SQL statement with bound parameters."""
        try:
            return self._conn.execute(sql, tuple(params))
        except sqlite3.Error as exc:
            raise _wrap_sqlite_error(exc) from exc

    def fetchall(self, sql: str, params: Sequence[Any] = ()) -> list[sqlite3.Row]:
        """Execute a query and return all rows."""
        cur = self.execute(sql, params)
        try:
            return cur.fetchall()
        except sqlite3.Error as exc:
            raise _wrap_sqlite_error(exc) from exc
        finally:
            cur.close()

    def fetchone(self, sql: str, params: Sequence[Any] = ()) -> sqlite3.Row | None:
        """Execute a query and return the first row, or None."""
        cur = self.execute(sql, params)
        try:
            return cur.fetchone()
        except sqlite3.Error as exc:
            raise _wrap_sqlite_error(exc) from exc
        finally:
            cur.close()

    def begin_immediate(self) -> None:
        """Start an explicit IMMEDIATE write transaction."""
        if self._read_only:
            raise ReadOnlyDatabaseError("Cannot begin write transaction on a read-only database.")
        self.execute("BEGIN IMMEDIATE")

    def commit(self) -> None:
        """Commit the active transaction."""
        self.execute("COMMIT")

    def rollback(self) -> None:
        """Rollback the active transaction if one is open."""
        if self.in_transaction:
            try:
                self._conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass

    # --- PRAGMA helpers ---

    def pragma_table_info(self, table_name: str) -> list[sqlite3.Row]:
        return self.fetchall(f"PRAGMA table_info({quote_ident(table_name)})")

    def pragma_foreign_key_list(self, table_name: str) -> list[sqlite3.Row]:
        return self.fetchall(f"PRAGMA foreign_key_list({quote_ident(table_name)})")

    def pragma_index_list(self, table_name: str) -> list[sqlite3.Row]:
        return self.fetchall(f"PRAGMA index_list({quote_ident(table_name)})")

    def pragma_index_info(self, index_name: str) -> list[sqlite3.Row]:
        return self.fetchall(f"PRAGMA index_info({quote_ident(index_name)})")

    def pragma_integrity_check(self) -> list[str]:
        rows = self.fetchall("PRAGMA integrity_check")
        return [str(r[0]) for r in rows]

    def get_metrics(self) -> DbMetrics:
        page_count_row = self.fetchone("PRAGMA page_count")
        page_size_row = self.fetchone("PRAGMA page_size")
        journal_row = self.fetchone("PRAGMA journal_mode")
        fk_row = self.fetchone("PRAGMA foreign_keys")
        return DbMetrics(
            sqlite_version=sqlite3.sqlite_version,
            page_count=int(page_count_row[0]) if page_count_row else 0,
            page_size=int(page_size_row[0]) if page_size_row else 0,
            journal_mode=str(journal_row[0]).upper() if journal_row else "UNKNOWN",
            foreign_keys=bool(fk_row[0]) if fk_row else False,
        )

    def close(self) -> None:
        """Close the underlying SQLite connection safely."""
        try:
            self._conn.close()
        except sqlite3.Error:
            pass
