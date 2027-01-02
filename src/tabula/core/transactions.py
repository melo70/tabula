"""Staging buffer, row identity keys, and SQL commit preview generation."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum, auto
from typing import Any

from tabula.db.connection import format_sql_literal, quote_ident
from tabula.db.introspection import TableDetails


class RowChangeKind(Enum):
    """Kind of staged row modification."""

    INSERT = auto()
    UPDATE = auto()
    DELETE = auto()


@dataclass(frozen=True)
class RowKey:
    """Immutable identifier for a persisted table row (PK columns or ``_rowid_``)."""

    table_name: str
    key_columns: tuple[tuple[str, Any], ...]
    uses_rowid: bool = False

    def where_clause(self) -> tuple[str, tuple[Any, ...]]:
        """Build a parameterized WHERE clause matching exactly this row."""
        if not self.key_columns:
            raise ValueError(f"RowKey for table '{self.table_name}' has no key columns.")
        parts: list[str] = []
        params: list[Any] = []
        for col, val in self.key_columns:
            ident = "_rowid_" if self.uses_rowid and col == "_rowid_" else quote_ident(col)
            if val is None:
                raise ValueError(
                    f"Key column '{col}' on table '{self.table_name}' is NULL; "
                    "cannot safely target a single row with IS NULL."
                )
            parts.append(f"{ident} = ?")
            params.append(val)
        return " AND ".join(parts), tuple(params)


@dataclass(frozen=True)
class CellChange:
    """Single staged cell edit storing both original and target values."""

    column: str
    old_value: Any
    new_value: Any


@dataclass
class StagedInsert:
    """A new row staged for INSERT."""

    temp_id: int
    table_name: str
    values: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class StagedDelete:
    """An existing row marked for DELETE."""

    table_name: str
    row_key: RowKey
    original_row: dict[str, Any]


@dataclass(frozen=True)
class SqlStatement:
    """A parameterized SQL statement ready for execution or preview."""

    sql: str
    params: tuple[Any, ...] = ()
    kind: RowChangeKind | None = None
    table_name: str = ""

    def render_literal_sql(self) -> str:
        """Substitute ``?`` placeholders with formatted SQLite literals for visual preview."""
        if not self.params:
            return self.sql
        out: list[str] = []
        param_idx = 0
        in_single = False
        in_double = False
        i = 0
        n = len(self.sql)
        while i < n:
            ch = self.sql[i]
            if ch == "'" and not in_double:
                out.append(ch)
                if in_single and i + 1 < n and self.sql[i + 1] == "'":
                    out.append("'")
                    i += 2
                    continue
                in_single = not in_single
            elif ch == '"' and not in_single:
                out.append(ch)
                if in_double and i + 1 < n and self.sql[i + 1] == '"':
                    out.append('"')
                    i += 2
                    continue
                in_double = not in_double
            elif ch == "?" and not in_single and not in_double and param_idx < len(self.params):
                out.append(format_sql_literal(self.params[param_idx]))
                param_idx += 1
            else:
                out.append(ch)
            i += 1
        return "".join(out)

    def render_parameterized_preview(self) -> str:
        """Format SQL with explicit parameter comment if parameters are present."""
        if not self.params:
            return f"{self.sql};"
        return f"{self.sql};  -- params: {list(self.params)!r}"


@dataclass(frozen=True)
class CommitPreview:
    """Preview of a pending staged transaction before COMMIT."""

    statements: tuple[SqlStatement, ...]
    inserts: int
    updates: int
    deletes: int
    warnings: tuple[str, ...]
    full_script: str

    @property
    def total_rows(self) -> int:
        return self.inserts + self.updates + self.deletes

    @property
    def is_empty(self) -> bool:
        return len(self.statements) == 0


class StagingBuffer:
    """In-memory staging area for safe DBeaver-style grid editing before COMMIT."""

    def __init__(self) -> None:
        self._updates: dict[RowKey, dict[str, CellChange]] = {}
        self._inserts: dict[int, StagedInsert] = {}
        self._deletes: dict[RowKey, StagedDelete] = {}
        self._next_insert_id: int = 1

    # --- Inspection helpers ---

    @property
    def is_empty(self) -> bool:
        return not (self._updates or self._inserts or self._deletes)

    @property
    def total_changes(self) -> int:
        return len(self._inserts) + len(self._updates) + len(self._deletes)

    def counts_by_kind(self) -> tuple[int, int, int]:
        """Return (insert_count, update_row_count, delete_count)."""
        return (len(self._inserts), len(self._updates), len(self._deletes))

    def get_row_status(self, row_key: RowKey) -> RowChangeKind | None:
        """Return the dominant staged status for a persisted row."""
        if row_key in self._deletes:
            return RowChangeKind.DELETE
        if row_key in self._updates:
            return RowChangeKind.UPDATE
        return None

    def get_cell_override(self, row_key: RowKey, column: str) -> tuple[bool, Any]:
        """Return ``(is_modified, value)`` for a cell in a persisted row."""
        row_changes = self._updates.get(row_key)
        if row_changes and column in row_changes:
            return True, row_changes[column].new_value
        return False, None

    def get_cell_change(self, row_key: RowKey, column: str) -> CellChange | None:
        row_changes = self._updates.get(row_key)
        if row_changes:
            return row_changes.get(column)
        return None

    def get_staged_inserts(self, table_name: str | None = None) -> list[StagedInsert]:
        items = list(self._inserts.values())
        if table_name is not None:
            items = [item for item in items if item.table_name == table_name]
        return sorted(items, key=lambda x: x.temp_id)

    def get_staged_insert(self, temp_id: int) -> StagedInsert | None:
        return self._inserts.get(temp_id)

    def get_staged_updates(self) -> dict[RowKey, dict[str, CellChange]]:
        return {k: dict(v) for k, v in self._updates.items()}

    def get_staged_deletes(self) -> dict[RowKey, StagedDelete]:
        return dict(self._deletes)

    # --- Mutations ---

    def stage_update(
        self,
        row_key: RowKey,
        column: str,
        original_value: Any,
        new_value: Any,
    ) -> CellChange | None:
        """Stage a cell update. Returns previous CellChange if one existed.

        If ``new_value`` matches the persisted original value, the cell change is
        automatically cleared so clean cells are never spuriously marked modified.
        """
        row_changes = self._updates.setdefault(row_key, {})
        previous = row_changes.get(column)
        base_original = previous.old_value if previous is not None else original_value

        if new_value == base_original and type(new_value) is type(base_original):
            row_changes.pop(column, None)
            if not row_changes:
                self._updates.pop(row_key, None)
        else:
            row_changes[column] = CellChange(
                column=column,
                old_value=base_original,
                new_value=new_value,
            )
        return previous

    def restore_cell_change(
        self,
        row_key: RowKey,
        column: str,
        previous: CellChange | None,
    ) -> None:
        """Restore a prior CellChange state (used by Command.undo)."""
        if previous is None:
            row_changes = self._updates.get(row_key)
            if row_changes is not None:
                row_changes.pop(column, None)
                if not row_changes:
                    self._updates.pop(row_key, None)
        else:
            self._updates.setdefault(row_key, {})[column] = previous

    def stage_insert(
        self,
        table_name: str,
        values: dict[str, Any],
        *,
        temp_id: int | None = None,
    ) -> StagedInsert:
        """Stage a new row for insertion."""
        if temp_id is None:
            assigned_id = self._next_insert_id
            self._next_insert_id += 1
        else:
            assigned_id = temp_id
            self._next_insert_id = max(self._next_insert_id, temp_id + 1)
        staged = StagedInsert(temp_id=assigned_id, table_name=table_name, values=dict(values))
        self._inserts[assigned_id] = staged
        return staged

    def update_staged_insert(self, temp_id: int, column: str, new_value: Any) -> Any:
        """Edit a column on a staged insert row, returning the previous value."""
        staged = self._inserts[temp_id]
        old = staged.values.get(column)
        staged.values[column] = new_value
        return old

    def remove_staged_insert(self, temp_id: int) -> StagedInsert | None:
        """Remove a staged insert row."""
        return self._inserts.pop(temp_id, None)

    def stage_delete(self, row_key: RowKey, original_row: dict[str, Any]) -> StagedDelete:
        """Mark an existing persisted row for deletion."""
        staged = StagedDelete(
            table_name=row_key.table_name,
            row_key=row_key,
            original_row=dict(original_row),
        )
        self._deletes[row_key] = staged
        return staged

    def unstage_delete(self, row_key: RowKey) -> StagedDelete | None:
        """Unmark a row previously scheduled for deletion."""
        return self._deletes.pop(row_key, None)

    def rollback(self) -> int:
        """Discard all staged inserts, updates, and deletes. Returns count discarded."""
        count = self.total_changes
        self._updates.clear()
        self._inserts.clear()
        self._deletes.clear()
        return count

    def snapshot(self) -> tuple[
        dict[RowKey, dict[str, CellChange]],
        dict[int, StagedInsert],
        dict[RowKey, StagedDelete],
    ]:
        """Deep-copy current staging state (for rollback undo)."""
        return (
            {k: dict(v) for k, v in self._updates.items()},
            {
                tid: StagedInsert(
                    temp_id=ins.temp_id,
                    table_name=ins.table_name,
                    values=dict(ins.values),
                )
                for tid, ins in self._inserts.items()
            },
            dict(self._deletes),
        )

    def restore_snapshot(
        self,
        snap: tuple[
            dict[RowKey, dict[str, CellChange]],
            dict[int, StagedInsert],
            dict[RowKey, StagedDelete],
        ],
    ) -> None:
        """Restore staging state from a snapshot."""
        updates, inserts, deletes = snap
        self._updates = {k: dict(v) for k, v in updates.items()}
        self._inserts = {
            tid: StagedInsert(
                temp_id=ins.temp_id,
                table_name=ins.table_name,
                values=dict(ins.values),
            )
            for tid, ins in inserts.items()
        }
        self._deletes = dict(deletes)

    # --- SQL generation ---

    def build_statements(self) -> tuple[list[SqlStatement], list[str]]:
        """Compile staged changes into parameterized SQL statements and warnings.

        Order: DELETE -> UPDATE (skipping rows also marked DELETE) -> INSERT.
        """
        statements: list[SqlStatement] = []
        warnings: list[str] = []
        rowid_tables_warned: set[str] = set()

        # 1. DELETEs
        for row_key, staged_del in self._deletes.items():
            if row_key.uses_rowid and row_key.table_name not in rowid_tables_warned:
                rowid_tables_warned.add(row_key.table_name)
                warnings.append(
                    f"Table '{row_key.table_name}' has no explicit PRIMARY KEY; "
                    "matching rows via internal _rowid_ with optimistic column guards."
                )
            where_sql, where_params = row_key.where_clause()
            extra_parts: list[str] = []
            extra_params: list[Any] = []
            if row_key.uses_rowid and staged_del.original_row:
                for orig_col in sorted(staged_del.original_row.keys()):
                    orig_val = staged_del.original_row[orig_col]
                    if orig_val is None:
                        extra_parts.append(f"{quote_ident(orig_col)} IS NULL")
                    else:
                        extra_parts.append(f"{quote_ident(orig_col)} = ?")
                        extra_params.append(orig_val)
            full_where = " AND ".join([where_sql, *extra_parts]) if extra_parts else where_sql
            sql = f"DELETE FROM {quote_ident(row_key.table_name)} WHERE {full_where}"
            statements.append(
                SqlStatement(
                    sql=sql,
                    params=where_params + tuple(extra_params),
                    kind=RowChangeKind.DELETE,
                    table_name=row_key.table_name,
                )
            )

        if len(self._deletes) >= 10:
            warnings.append(f"Bulk delete warning: {len(self._deletes)} rows will be deleted.")

        # 2. UPDATEs (skip rows already marked for deletion)
        for row_key, changes in self._updates.items():
            if row_key in self._deletes or not changes:
                continue
            if row_key.uses_rowid and row_key.table_name not in rowid_tables_warned:
                rowid_tables_warned.add(row_key.table_name)
                warnings.append(
                    f"Table '{row_key.table_name}' has no explicit PRIMARY KEY; "
                    "matching rows via internal _rowid_ with optimistic column guards."
                )
            set_clauses: list[str] = []
            set_params: list[Any] = []
            guard_clauses: list[str] = []
            guard_params: list[Any] = []
            for col in sorted(changes.keys()):
                set_clauses.append(f"{quote_ident(col)} = ?")
                set_params.append(changes[col].new_value)
                # Optimistic concurrency guard on modified columns (critical for _rowid_ & concurrent edits)
                if row_key.uses_rowid:
                    old_val = changes[col].old_value
                    if old_val is None:
                        guard_clauses.append(f"{quote_ident(col)} IS NULL")
                    else:
                        guard_clauses.append(f"{quote_ident(col)} = ?")
                        guard_params.append(old_val)
            where_sql, where_params = row_key.where_clause()
            full_where = " AND ".join([where_sql, *guard_clauses]) if guard_clauses else where_sql
            sql = (
                f"UPDATE {quote_ident(row_key.table_name)} "
                f"SET {', '.join(set_clauses)} WHERE {full_where}"
            )
            statements.append(
                SqlStatement(
                    sql=sql,
                    params=tuple(set_params) + where_params + tuple(guard_params),
                    kind=RowChangeKind.UPDATE,
                    table_name=row_key.table_name,
                )
            )

        # 3. INSERTs
        for ins in self.get_staged_inserts():
            cols = [c for c, v in ins.values.items() if v is not None]
            if cols:
                col_list = ", ".join(quote_ident(c) for c in cols)
                placeholders = ", ".join("?" for _ in cols)
                params = tuple(ins.values[c] for c in cols)
                sql = (
                    f"INSERT INTO {quote_ident(ins.table_name)} "
                    f"({col_list}) VALUES ({placeholders})"
                )
            else:
                sql = f"INSERT INTO {quote_ident(ins.table_name)} DEFAULT VALUES"
                params = ()
            statements.append(
                SqlStatement(
                    sql=sql,
                    params=params,
                    kind=RowChangeKind.INSERT,
                    table_name=ins.table_name,
                )
            )

        return statements, warnings

    def build_commit_preview(
        self,
        table_details: dict[str, TableDetails] | None = None,
        *,
        inline_literals: bool = False,
    ) -> CommitPreview:
        """Build a complete ``CommitPreview`` with transactional wrapper and warnings."""
        statements, warnings = self.build_statements()

        if table_details:
            for tbl_name, details in table_details.items():
                if not details.primary_key_columns and not details.has_rowid:
                    warnings.append(
                        f"Table '{tbl_name}' has neither PRIMARY KEY nor rowid."
                    )

        lines: list[str] = ["BEGIN IMMEDIATE;"]
        for stmt in statements:
            if inline_literals:
                lines.append(f"{stmt.render_literal_sql()};")
            else:
                lines.append(stmt.render_parameterized_preview())
        lines.append("COMMIT;")

        effective_updates = sum(
            1 for rk, ch in self._updates.items() if rk not in self._deletes and ch
        )
        return CommitPreview(
            statements=tuple(statements),
            inserts=len(self._inserts),
            updates=effective_updates,
            deletes=len(self._deletes),
            warnings=tuple(warnings),
            full_script="\n".join(lines),
        )
