"""High-level SQLite Repository/Facade for paging, queries, and transactions."""

from __future__ import annotations

import re
import time
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum, auto
from typing import Any

from tabula.core.transactions import RowKey, SqlStatement
from tabula.db.connection import (
    DbMetrics,
    ReadOnlyDatabaseError,
    SQLiteConnection,
    SQLiteError,
    quote_ident,
)
from tabula.db.introspection import SchemaIntrospector, SchemaTree, TableDetails


class StatementKind(Enum):
    """High-level SQL statement classification."""

    READ = auto()
    WRITE = auto()
    DDL = auto()
    PRAGMA = auto()
    TRANSACTION = auto()
    UNKNOWN = auto()


_LEADING_COMMENT_RE = re.compile(
    r"^(?:\s|--[^\n]*(?:\n|$)|/\*.*?\*/)+",
    re.DOTALL,
)

_DDL_KEYWORDS = frozenset({"CREATE", "ALTER", "DROP", "VACUUM", "REINDEX", "ATTACH", "DETACH"})
_WRITE_KEYWORDS = frozenset({"INSERT", "UPDATE", "DELETE", "REPLACE"})
_READ_KEYWORDS = frozenset({"SELECT", "WITH", "EXPLAIN", "VALUES"})
_TX_KEYWORDS = frozenset({"BEGIN", "COMMIT", "END", "ROLLBACK", "SAVEPOINT", "RELEASE"})


def classify_sql(sql: str) -> StatementKind:
    """Classify a SQL statement into READ, WRITE, DDL, PRAGMA, TRANSACTION, or UNKNOWN."""
    stripped = _LEADING_COMMENT_RE.sub("", sql).strip()
    if not stripped:
        return StatementKind.UNKNOWN
    match = re.match(r"([A-Za-z]+)", stripped)
    if not match:
        return StatementKind.UNKNOWN
    keyword = match.group(1).upper()
    if keyword in _READ_KEYWORDS:
        return StatementKind.READ
    if keyword in _WRITE_KEYWORDS:
        return StatementKind.WRITE
    if keyword in _DDL_KEYWORDS:
        return StatementKind.DDL
    if keyword == "PRAGMA":
        return StatementKind.PRAGMA
    if keyword in _TX_KEYWORDS:
        return StatementKind.TRANSACTION
    return StatementKind.UNKNOWN


@dataclass(frozen=True)
class QueryResult:
    """Result of a table page fetch or arbitrary SQL query."""

    columns: tuple[str, ...]
    rows: tuple[tuple[Any, ...], ...]
    row_keys: tuple[RowKey | None, ...]
    total_rows: int | None
    rows_affected: int
    elapsed_ms: float
    statement_kind: StatementKind
    source_table: str | None = None
    is_editable: bool = False


@dataclass(frozen=True)
class BatchExecutionResult:
    """Result of executing a transactional staging batch."""

    statements_executed: int
    rows_affected: int
    elapsed_ms: float


class SQLiteRepository:
    """Facade combining SQLiteConnection and SchemaIntrospector."""

    def __init__(self, connection: SQLiteConnection) -> None:
        self._conn = connection
        self._introspector = SchemaIntrospector(connection)

    @property
    def connection(self) -> SQLiteConnection:
        return self._conn

    @property
    def introspector(self) -> SchemaIntrospector:
        return self._introspector

    @property
    def read_only(self) -> bool:
        return self._conn.read_only

    @property
    def db_path(self) -> str:
        return self._conn.db_path

    def get_metrics(self) -> DbMetrics:
        return self._conn.get_metrics()

    def load_schema_tree(self, *, include_internal: bool = False) -> SchemaTree:
        return self._introspector.load_schema_tree(include_internal=include_internal)

    def get_table_details(self, name: str) -> TableDetails:
        return self._introspector.get_table_details(name)

    def run_integrity_check(self) -> list[str]:
        return self._introspector.run_integrity_check()

    def fetch_table_page(
        self,
        table_name: str,
        *,
        limit: int = 50,
        offset: int = 0,
        order_by: str | None = None,
        order_desc: bool = False,
        where_clause: str | None = None,
        params: Sequence[Any] = (),
    ) -> QueryResult:
        """Fetch a paginated slice of a table or view with safe row identity tracking."""
        start = time.perf_counter()
        details = self._introspector.get_table_details(table_name)
        quoted_table = quote_ident(table_name)
        col_names = [c.name for c in details.columns]

        if not col_names:
            return QueryResult(
                columns=(),
                rows=(),
                row_keys=(),
                total_rows=0,
                rows_affected=0,
                elapsed_ms=(time.perf_counter() - start) * 1000.0,
                statement_kind=StatementKind.READ,
                source_table=table_name,
                is_editable=False,
            )

        pk_cols = details.primary_key_columns
        use_rowid = details.obj_type == "table" and not pk_cols and details.has_rowid
        is_editable = details.is_editable and not self._conn.read_only

        select_parts = [quote_ident(c) for c in col_names]
        if use_rowid:
            select_sql = f"_rowid_ AS \"__tabula_rowid__\", {', '.join(select_parts)}"
        else:
            select_sql = ", ".join(select_parts)

        where_sql = ""
        if where_clause and where_clause.strip():
            where_sql = f" WHERE {where_clause.strip()}"

        order_sql = ""
        if order_by is not None:
            if order_by not in col_names:
                raise SQLiteError(f"Unknown sort column '{order_by}' on table '{table_name}'.")
            direction = "DESC" if order_desc else "ASC"
            order_sql = f" ORDER BY {quote_ident(order_by)} {direction}"

        # Exact filtered total count
        count_row = self._conn.fetchone(
            f"SELECT COUNT(*) FROM {quoted_table}{where_sql}",
            params,
        )
        total_rows = int(count_row[0]) if count_row is not None else 0

        data_sql = f"SELECT {select_sql} FROM {quoted_table}{where_sql}{order_sql} LIMIT ? OFFSET ?"
        raw_rows = self._conn.fetchall(data_sql, (*params, limit, offset))

        pk_indices = [col_names.index(pk) for pk in pk_cols]
        rows: list[tuple[Any, ...]] = []
        row_keys: list[RowKey | None] = []

        for raw in raw_rows:
            if use_rowid:
                rowid_val = raw[0]
                values = tuple(raw[i + 1] for i in range(len(col_names)))
                row_key: RowKey | None = RowKey(
                    table_name=table_name,
                    key_columns=(("_rowid_", rowid_val),),
                    uses_rowid=True,
                )
            else:
                values = tuple(raw[i] for i in range(len(col_names)))
                if pk_cols and details.obj_type == "table":
                    row_key = RowKey(
                        table_name=table_name,
                        key_columns=tuple(
                            (pk_cols[i], values[pk_indices[i]]) for i in range(len(pk_cols))
                        ),
                        uses_rowid=False,
                    )
                else:
                    row_key = None
            rows.append(values)
            row_keys.append(row_key)

        elapsed_ms = (time.perf_counter() - start) * 1000.0
        return QueryResult(
            columns=tuple(col_names),
            rows=tuple(rows),
            row_keys=tuple(row_keys),
            total_rows=total_rows,
            rows_affected=len(rows),
            elapsed_ms=elapsed_ms,
            statement_kind=StatementKind.READ,
            source_table=table_name,
            is_editable=is_editable,
        )

    def execute_sql(self, sql: str, params: Sequence[Any] = ()) -> QueryResult:
        """Execute an arbitrary SQL statement and return structured results."""
        kind = classify_sql(sql)
        if self._conn.read_only and kind in (StatementKind.WRITE, StatementKind.DDL):
            raise ReadOnlyDatabaseError("Write/DDL statements are disabled in read-only mode.")

        start = time.perf_counter()
        cur = self._conn.execute(sql, params)
        try:
            if cur.description is not None:
                columns = tuple(str(col[0]) for col in cur.description)
                fetched = cur.fetchall()
                rows = tuple(tuple(r[i] for i in range(len(columns))) for r in fetched)
                row_keys: tuple[RowKey | None, ...] = tuple(None for _ in rows)
                rows_affected = len(rows)
            else:
                columns = ()
                rows = ()
                row_keys = ()
                rows_affected = cur.rowcount if cur.rowcount is not None and cur.rowcount >= 0 else 0
        finally:
            cur.close()

        elapsed_ms = (time.perf_counter() - start) * 1000.0
        return QueryResult(
            columns=columns,
            rows=rows,
            row_keys=row_keys,
            total_rows=len(rows) if columns else None,
            rows_affected=rows_affected,
            elapsed_ms=elapsed_ms,
            statement_kind=kind,
            source_table=None,
            is_editable=False,
        )

    def execute_transaction_batch(
        self,
        statements: Sequence[SqlStatement],
    ) -> BatchExecutionResult:
        """Atomically execute a batch of parameterized statements under BEGIN IMMEDIATE."""
        if self._conn.read_only:
            raise ReadOnlyDatabaseError("Cannot commit staged changes in read-only mode.")
        if not statements:
            return BatchExecutionResult(statements_executed=0, rows_affected=0, elapsed_ms=0.0)

        start = time.perf_counter()
        total_affected = 0
        self._conn.begin_immediate()
        try:
            for stmt in statements:
                cur = self._conn.execute(stmt.sql, stmt.params)
                try:
                    if cur.rowcount is not None and cur.rowcount >= 0:
                        total_affected += cur.rowcount
                finally:
                    cur.close()
            self._conn.commit()
        except Exception:
            self._conn.rollback()
            raise

        elapsed_ms = (time.perf_counter() - start) * 1000.0
        return BatchExecutionResult(
            statements_executed=len(statements),
            rows_affected=total_affected,
            elapsed_ms=elapsed_ms,
        )

    def close(self) -> None:
        self._conn.close()
