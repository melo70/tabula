"""Command pattern implementation for reversible staging edits and SQL execution."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from tabula.core.state import StateStore
from tabula.core.transactions import (
    CellChange,
    RowKey,
    StagedDelete,
    StagedInsert,
    StagingBuffer,
)
from tabula.db.repository import BatchExecutionResult, QueryResult, SQLiteRepository, StatementKind


class Command(ABC):
    """Encapsulated executable action supporting optional undo/redo."""

    @property
    @abstractmethod
    def description(self) -> str:
        """Concise human-readable description of this command."""

    @property
    def is_undoable(self) -> bool:
        """Whether this command can be pushed onto the undo stack."""
        return True

    @abstractmethod
    def execute(self) -> None:
        """Perform the command."""

    @abstractmethod
    def undo(self) -> None:
        """Revert the effects of ``execute()``."""


class CommandHistory:
    """Manages undo and redo stacks for executed commands."""

    def __init__(self, max_depth: int = 100) -> None:
        self._max_depth = max(1, max_depth)
        self._undo_stack: list[Command] = []
        self._redo_stack: list[Command] = []

    @property
    def can_undo(self) -> bool:
        return bool(self._undo_stack)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo_stack)

    @property
    def undo_count(self) -> int:
        return len(self._undo_stack)

    @property
    def redo_count(self) -> int:
        return len(self._redo_stack)

    def execute(self, command: Command) -> None:
        """Execute a command and record it on the undo stack if undoable."""
        command.execute()
        if command.is_undoable:
            self._undo_stack.append(command)
            if len(self._undo_stack) > self._max_depth:
                self._undo_stack.pop(0)
            self._redo_stack.clear()

    def undo(self) -> Command | None:
        """Undo the most recent command and move it to the redo stack."""
        if not self._undo_stack:
            return None
        cmd = self._undo_stack.pop()
        cmd.undo()
        self._redo_stack.append(cmd)
        return cmd

    def redo(self) -> Command | None:
        """Re-execute the most recently undone command."""
        if not self._redo_stack:
            return None
        cmd = self._redo_stack.pop()
        cmd.execute()
        self._undo_stack.append(cmd)
        return cmd

    def clear(self) -> None:
        """Clear both undo and redo stacks."""
        self._undo_stack.clear()
        self._redo_stack.clear()


class EditCellCommand(Command):
    """Stage an update to a single cell of a persisted table row."""

    def __init__(
        self,
        staging: StagingBuffer,
        row_key: RowKey,
        column: str,
        original_value: Any,
        new_value: Any,
        state: StateStore | None = None,
    ) -> None:
        self._staging = staging
        self._row_key = row_key
        self._column = column
        self._original_value = original_value
        self._new_value = new_value
        self._state = state
        self._previous_change: CellChange | None = None

    @property
    def description(self) -> str:
        return f"Edit {self._row_key.table_name}.{self._column}"

    def execute(self) -> None:
        self._previous_change = self._staging.stage_update(
            self._row_key,
            self._column,
            self._original_value,
            self._new_value,
        )
        if self._state is not None:
            self._state.notify_staging_changed("update")

    def undo(self) -> None:
        self._staging.restore_cell_change(
            self._row_key,
            self._column,
            self._previous_change,
        )
        if self._state is not None:
            self._state.notify_staging_changed("undo_update")


class EditStagedInsertCellCommand(Command):
    """Edit a cell on a newly staged INSERT row."""

    def __init__(
        self,
        staging: StagingBuffer,
        temp_id: int,
        column: str,
        new_value: Any,
        state: StateStore | None = None,
    ) -> None:
        self._staging = staging
        self._temp_id = temp_id
        self._column = column
        self._new_value = new_value
        self._state = state
        self._previous_value: Any = None

    @property
    def description(self) -> str:
        return f"Edit staged insert #{self._temp_id}.{self._column}"

    def execute(self) -> None:
        self._previous_value = self._staging.update_staged_insert(
            self._temp_id,
            self._column,
            self._new_value,
        )
        if self._state is not None:
            self._state.notify_staging_changed("edit_insert")

    def undo(self) -> None:
        self._staging.update_staged_insert(
            self._temp_id,
            self._column,
            self._previous_value,
        )
        if self._state is not None:
            self._state.notify_staging_changed("undo_edit_insert")


class InsertRowCommand(Command):
    """Stage a new row for insertion into a table."""

    def __init__(
        self,
        staging: StagingBuffer,
        table_name: str,
        values: dict[str, Any],
        state: StateStore | None = None,
    ) -> None:
        self._staging = staging
        self._table_name = table_name
        self._values = dict(values)
        self._state = state
        self._created: StagedInsert | None = None

    @property
    def created_insert(self) -> StagedInsert | None:
        return self._created

    @property
    def description(self) -> str:
        return f"Insert row into {self._table_name}"

    def execute(self) -> None:
        temp_id = self._created.temp_id if self._created is not None else None
        self._created = self._staging.stage_insert(
            self._table_name,
            self._values,
            temp_id=temp_id,
        )
        if self._state is not None:
            self._state.notify_staging_changed("insert")

    def undo(self) -> None:
        if self._created is not None:
            self._staging.remove_staged_insert(self._created.temp_id)
            if self._state is not None:
                self._state.notify_staging_changed("undo_insert")


class RemoveStagedInsertCommand(Command):
    """Remove a staged insert row (e.g., pressing delete on a newly added row)."""

    def __init__(
        self,
        staging: StagingBuffer,
        temp_id: int,
        state: StateStore | None = None,
    ) -> None:
        self._staging = staging
        self._temp_id = temp_id
        self._state = state
        self._removed: StagedInsert | None = None

    @property
    def description(self) -> str:
        return f"Remove staged insert #{self._temp_id}"

    def execute(self) -> None:
        self._removed = self._staging.remove_staged_insert(self._temp_id)
        if self._state is not None:
            self._state.notify_staging_changed("remove_insert")

    def undo(self) -> None:
        if self._removed is not None:
            self._staging.stage_insert(
                self._removed.table_name,
                self._removed.values,
                temp_id=self._removed.temp_id,
            )
            if self._state is not None:
                self._state.notify_staging_changed("undo_remove_insert")


class ToggleDeleteRowCommand(Command):
    """Toggle DELETE staging status on an existing persisted row."""

    def __init__(
        self,
        staging: StagingBuffer,
        row_key: RowKey,
        original_row: dict[str, Any],
        state: StateStore | None = None,
    ) -> None:
        self._staging = staging
        self._row_key = row_key
        self._original_row = dict(original_row)
        self._state = state
        self._was_deleted: bool = False
        self._prev_deleted: StagedDelete | None = None

    @property
    def description(self) -> str:
        return f"Toggle delete on {self._row_key.table_name}"

    def execute(self) -> None:
        existing = self._staging.get_staged_deletes().get(self._row_key)
        if existing is not None:
            self._was_deleted = True
            self._prev_deleted = self._staging.unstage_delete(self._row_key)
        else:
            self._was_deleted = False
            self._staging.stage_delete(self._row_key, self._original_row)
        if self._state is not None:
            self._state.notify_staging_changed("toggle_delete")

    def undo(self) -> None:
        if self._was_deleted:
            if self._prev_deleted is not None:
                self._staging.stage_delete(self._row_key, self._prev_deleted.original_row)
        else:
            self._staging.unstage_delete(self._row_key)
        if self._state is not None:
            self._state.notify_staging_changed("undo_toggle_delete")


class RollbackStagingCommand(Command):
    """Discard all staged edits while keeping snapshot for Undo."""

    def __init__(
        self,
        staging: StagingBuffer,
        state: StateStore | None = None,
    ) -> None:
        self._staging = staging
        self._state = state
        self._snapshot: tuple[
            dict[RowKey, dict[str, CellChange]],
            dict[int, StagedInsert],
            dict[RowKey, StagedDelete],
        ] | None = None
        self.discarded_count: int = 0

    @property
    def description(self) -> str:
        return "Rollback staged changes"

    def execute(self) -> None:
        self._snapshot = self._staging.snapshot()
        self.discarded_count = self._staging.rollback()
        if self._state is not None:
            self._state.notify_staging_changed("rollback")

    def undo(self) -> None:
        if self._snapshot is not None:
            self._staging.restore_snapshot(self._snapshot)
            if self._state is not None:
                self._state.notify_staging_changed("undo_rollback")


class CommitStagingCommand(Command):
    """Commit staged changes atomically to SQLite (non-undoable once persisted)."""

    def __init__(
        self,
        repository: SQLiteRepository,
        staging: StagingBuffer,
        state: StateStore | None = None,
    ) -> None:
        self._repository = repository
        self._staging = staging
        self._state = state
        self.result: BatchExecutionResult | None = None

    @property
    def description(self) -> str:
        return "Commit staged transaction"

    @property
    def is_undoable(self) -> bool:
        return False

    def execute(self) -> None:
        statements, _ = self._staging.build_statements()
        self.result = self._repository.execute_transaction_batch(statements)
        self._staging.rollback()
        if self._state is not None:
            self._state.notify_staging_changed("commit")

    def undo(self) -> None:
        raise NotImplementedError("Committed database transactions cannot be undone in memory.")


class ExecuteSqlCommand(Command):
    """Execute a SQL statement through the repository and update state."""

    def __init__(
        self,
        repository: SQLiteRepository,
        sql: str,
        state: StateStore | None = None,
        *,
        max_rows: int = 10_000,
    ) -> None:
        self._repository = repository
        self._sql = sql
        self._state = state
        self._max_rows = max_rows
        self.result: QueryResult | None = None

    @property
    def description(self) -> str:
        snippet = " ".join(self._sql.strip().split())[:40]
        return f"Execute SQL: {snippet}"

    @property
    def is_undoable(self) -> bool:
        return False

    def execute(self) -> None:
        self.result = self._repository.execute_sql(self._sql, max_rows=self._max_rows)
        if self._state is not None:
            self._state.record_query_history(self._sql)
            self._state.notify_query_executed(
                kind=self.result.statement_kind.name,
                row_count=self.result.rows_affected,
                elapsed_ms=self.result.elapsed_ms,
            )
            if self.result.columns:
                self._state.apply_query_result(self.result, reset_cursor=True)
            if self.result.statement_kind == StatementKind.DDL:
                tree = self._repository.load_schema_tree(
                    include_internal=self._state.show_internal_tables
                )
                self._state.set_schema_tree(tree, reason="ddl")

    def undo(self) -> None:
        raise NotImplementedError("Arbitrary SQL execution cannot be undone automatically.")
