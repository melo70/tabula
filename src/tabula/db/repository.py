"""High-level SQLite Repository/Facade for paging, queries, and transactions."""

from __future__ import annotations

import re
import time
from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum, auto
from typing import Any

from tabula.core.transactions import RowChangeKind, RowKey, SqlStatement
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

_SIMPLE_SELECT_RE = re.compile(
    r"^\s*SELECT\s+(?P<select>.+?)\s+FROM\s+"
    r"(?:\"(?P<q_tbl>[^\"]+)\"|`(?P<b_tbl>[^`]+)`|(?P<p_tbl>[A-Za-z_][A-Za-z0-9_]*))"
    r"(?:\s+(?:AS\s+)?(?P<alias>(?!WHERE\b|ORDER\b|LIMIT\b|OFFSET\b|GROUP\b|HAVING\b|JOIN\b|LEFT\b|RIGHT\b|INNER\b|OUTER\b|CROSS\b|UNION\b)[A-Za-z_][A-Za-z0-9_]*))?"
    r"(?P<tail>\s*(?:$|;|WHERE\b.*|ORDER\s+BY\b.*|LIMIT\b.*|OFFSET\b.*))$",
    re.IGNORECASE | re.DOTALL,
)
_DISALLOWED_EDIT_SQL_RE = re.compile(
    r"\b(?:JOIN|GROUP\s+BY|HAVING|UNION|INTERSECT|EXCEPT)\b",
    re.IGNORECASE,
)


_SIMPLE_SELECT_COL_RE = re.compile(
    r"^\s*(?:(?:[A-Za-z_][A-Za-z0-9_]*\.)?(?:\"[^\"]+\"|`[^`]+`|[A-Za-z_][A-Za-z0-9_]*|\*))\s*$"
)
_WRITABLE_CTE_RE = re.compile(
    r"\b(?:INSERT|UPDATE|DELETE|REPLACE)\b",
    re.IGNORECASE,
)


def _strip_sql_strings_and_comments(sql: str) -> str:
    """Strip single/double-quoted literals and SQL comments for safe structural checks."""
    out: list[str] = []
    i, n = 0, len(sql)
    while i < n:
        ch = sql[i]
        if ch == "'" or ch == '"':
            quote = ch
            i += 1
            while i < n:
                if sql[i] == quote:
                    if i + 1 < n and sql[i + 1] == quote:
                        i += 2
                        continue
                    i += 1
                    break
                i += 1
            out.append(" ")
        elif ch == "-" and i + 1 < n and sql[i + 1] == "-":
            while i < n and sql[i] != "\n":
                i += 1
        elif ch == "/" and i + 1 < n and sql[i + 1] == "*":
            i += 2
            while i + 1 < n and not (sql[i] == "*" and sql[i + 1] == "/"):
                i += 1
            i += 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def classify_sql(sql: str) -> StatementKind:
    """Classify a SQL statement into READ, WRITE, DDL, PRAGMA, TRANSACTION, or UNKNOWN."""
    stripped = _LEADING_COMMENT_RE.sub("", sql).strip()
    if not stripped:
        return StatementKind.UNKNOWN
    match = re.match(r"([A-Za-z]+)", stripped)
    if not match:
        return StatementKind.UNKNOWN
    keyword = match.group(1).upper()
    if keyword == "WITH":
        # Writable CTEs (`WITH ... INSERT/UPDATE/DELETE`) mutate the database
        structural = _strip_sql_strings_and_comments(stripped)
        if _WRITABLE_CTE_RE.search(structural):
            return StatementKind.WRITE
        return StatementKind.READ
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
    truncated: bool = False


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
            cleaned_where = where_clause.strip()
            if ";" in _strip_sql_strings_and_comments(cleaned_where):
                raise SQLiteError("WHERE filter cannot contain multiple SQL statements (';').")
            where_sql = f" WHERE ({cleaned_where})"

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
                    pk_pairs = tuple(
                        (pk_cols[i], values[pk_indices[i]]) for i in range(len(pk_cols))
                    )
                    # Never emit `WHERE pk IS NULL` (SQLite allows multiple NULL PKs)
                    if any(val is None for _, val in pk_pairs):
                        row_key = None
                    else:
                        row_key = RowKey(
                            table_name=table_name,
                            key_columns=pk_pairs,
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

    def _detect_single_table_select(self, sql: str) -> tuple[str, bool] | None:
        """If ``sql`` is a simple single-table SELECT, return ``(table_name, is_select_star)``."""
        cleaned = _LEADING_COMMENT_RE.sub("", sql).strip().rstrip(";").strip()
        match = _SIMPLE_SELECT_RE.match(cleaned)
        if not match:
            return None
        select_expr = match.group("select").strip()
        if re.match(r"^DISTINCT\b", select_expr, re.IGNORECASE):
            return None
        # Reject aliased/computed SELECT projections (e.g. `other_col AS id`) to prevent PK spoofing
        if select_expr != "*":
            if any(not _SIMPLE_SELECT_COL_RE.match(part) for part in select_expr.split(",")):
                return None
        tail = match.group("tail") or ""
        if _DISALLOWED_EDIT_SQL_RE.search(tail):
            return None
        raw_tbl = match.group("q_tbl") or match.group("b_tbl") or match.group("p_tbl")
        if not raw_tbl:
            return None
        master = self._conn.fetchone(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND lower(name) = lower(?)",
            (raw_tbl,),
        )
        if master is None:
            return None
        is_star = select_expr == "*"
        return str(master["name"]), is_star

    def execute_sql(
        self,
        sql: str,
        params: Sequence[Any] = (),
        *,
        max_rows: int = 10_000,
    ) -> QueryResult:
        """Execute an arbitrary SQL statement and return structured results.

        Single-table SELECT queries on writable tables automatically retain RowKeys
        so results can be edited on the fly in the Data Grid (DBeaver-style).
        """
        kind = classify_sql(sql)
        if self._conn.read_only and kind in (StatementKind.WRITE, StatementKind.DDL):
            raise ReadOnlyDatabaseError("Write/DDL statements are disabled in read-only mode.")

        source_table: str | None = None
        is_editable = False
        injected_rowid = False
        truncated = False
        exec_sql = sql
        table_details: TableDetails | None = None

        if kind == StatementKind.READ:
            detected = self._detect_single_table_select(sql)
            if detected is not None:
                tbl_name, is_star = detected
                table_details = self._introspector.get_table_details(tbl_name)
                source_table = tbl_name
                if (
                    is_star
                    and not table_details.primary_key_columns
                    and table_details.has_rowid
                ):
                    # Inject hidden _rowid_ for `SELECT * FROM pk_less_table` so rows stay editable
                    exec_sql = re.sub(
                        r"(\bSELECT\s+)\*",
                        r'\1_rowid_ AS "__tabula_rowid__", *',
                        sql,
                        count=1,
                        flags=re.IGNORECASE,
                    )
                    injected_rowid = True

        start = time.perf_counter()
        cur = self._conn.execute(exec_sql, params)
        try:
            if cur.description is not None:
                raw_cols = tuple(str(col[0]) for col in cur.description)
                row_cap = max(1, max_rows)
                fetched = cur.fetchmany(row_cap + 1)
                if len(fetched) > row_cap:
                    fetched = fetched[:row_cap]
                    truncated = True
                if injected_rowid and raw_cols and raw_cols[0] == "__tabula_rowid__":
                    columns = raw_cols[1:]
                    rows = tuple(tuple(r[i + 1] for i in range(len(columns))) for r in fetched)
                    assert source_table is not None
                    row_keys: tuple[RowKey | None, ...] = tuple(
                        RowKey(
                            table_name=source_table,
                            key_columns=(("_rowid_", r[0]),),
                            uses_rowid=True,
                        )
                        for r in fetched
                    )
                    is_editable = not self._conn.read_only
                else:
                    columns = raw_cols
                    rows = tuple(tuple(r[i] for i in range(len(columns))) for r in fetched)
                    row_keys, is_editable = self._resolve_query_row_keys(
                        table_details,
                        columns,
                        rows,
                    )
                rows_affected = len(rows)
            else:
                columns = ()
                rows = ()
                row_keys = ()
                rows_affected = cur.rowcount if cur.rowcount is not None and cur.rowcount >= 0 else 0
                source_table = None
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
            source_table=source_table if is_editable else None,
            is_editable=is_editable,
            truncated=truncated,
        )

    def _resolve_query_row_keys(
        self,
        details: TableDetails | None,
        columns: tuple[str, ...],
        rows: tuple[tuple[Any, ...], ...],
    ) -> tuple[tuple[RowKey | None, ...], bool]:
        """Build RowKeys for a single-table SELECT if PK columns (or _rowid_) are present."""
        if details is None or not details.is_editable or self._conn.read_only:
            return tuple(None for _ in rows), False

        table_col_names = {c.name for c in details.columns}
        col_index = {name: idx for idx, name in enumerate(columns)}

        pk_cols = details.primary_key_columns
        if pk_cols and all(pk in col_index for pk in pk_cols):
            # Ensure all non-PK columns are actual table columns or safely editable
            if any(c in table_col_names for c in columns):
                pk_indices = [col_index[pk] for pk in pk_cols]
                keys_list: list[RowKey | None] = []
                for row in rows:
                    pk_pairs = tuple((pk_cols[i], row[pk_indices[i]]) for i in range(len(pk_cols)))
                    if any(val is None for _, val in pk_pairs):
                        keys_list.append(None)
                    else:
                        keys_list.append(
                            RowKey(
                                table_name=details.name,
                                key_columns=pk_pairs,
                                uses_rowid=False,
                            )
                        )
                return tuple(keys_list), any(k is not None for k in keys_list)

        for rowid_alias in ("_rowid_", "rowid", "oid"):
            if rowid_alias in col_index and details.has_rowid:
                ridx = col_index[rowid_alias]
                keys = tuple(
                    RowKey(
                        table_name=details.name,
                        key_columns=(("_rowid_", row[ridx]),),
                        uses_rowid=True,
                    )
                    for row in rows
                )
                return keys, True

        return tuple(None for _ in rows), False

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
                    affected = cur.rowcount if cur.rowcount is not None and cur.rowcount >= 0 else 0
                    if stmt.kind in (RowChangeKind.UPDATE, RowChangeKind.DELETE) and affected != 1:
                        raise SQLiteError(
                            f"Concurrency conflict on '{stmt.table_name}': "
                            f"{stmt.kind.name} expected 1 row, affected {affected}. "
                            "Transaction rolled back."
                        )
                    total_affected += affected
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
