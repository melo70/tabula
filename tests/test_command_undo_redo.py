"""Unit tests for Command Pattern undo/redo over StagingBuffer and SQL execution."""

from __future__ import annotations

from tabula.config import AppConfig
from tabula.core.events import Event, EventKind
from tabula.core.state import StateStore
from tabula.core.transactions import RowChangeKind, RowKey
from tabula.db.connection import SQLiteConnection
from tabula.db.repository import SQLiteRepository
from tabula.patterns.command import (
    CommandHistory,
    CommitStagingCommand,
    EditCellCommand,
    EditStagedInsertCellCommand,
    ExecuteSqlCommand,
    InsertRowCommand,
    RemoveStagedInsertCommand,
    RollbackStagingCommand,
    ToggleDeleteRowCommand,
)
from tabula.patterns.observer import Observer


class _EventRecorder(Observer):
    def __init__(self) -> None:
        self.events: list[Event] = []

    def on_event(self, event: Event) -> None:
        self.events.append(event)


def test_edit_cell_undo_redo_cycle() -> None:
    state = StateStore(AppConfig())
    recorder = _EventRecorder()
    state.attach(recorder, EventKind.TRANSACTION_CHANGED)
    history = CommandHistory()
    rk = RowKey("users", (("id", 1),))

    history.execute(EditCellCommand(state.staging, rk, "name", "Alice", "Bob", state=state))
    assert state.staging.get_cell_override(rk, "name") == (True, "Bob")
    assert history.can_undo and not history.can_redo

    history.execute(EditCellCommand(state.staging, rk, "name", "Alice", "Charlie", state=state))
    assert state.staging.get_cell_override(rk, "name") == (True, "Charlie")

    history.undo()
    assert state.staging.get_cell_override(rk, "name") == (True, "Bob")

    history.undo()
    assert state.staging.is_empty

    history.redo()
    assert state.staging.get_cell_override(rk, "name") == (True, "Bob")
    history.redo()
    assert state.staging.get_cell_override(rk, "name") == (True, "Charlie")
    assert len(recorder.events) == 6


def test_insert_edit_remove_and_delete_toggle_undo_redo() -> None:
    state = StateStore(AppConfig())
    history = CommandHistory()

    ins_cmd = InsertRowCommand(state.staging, "users", {"id": 10, "name": "New"}, state=state)
    history.execute(ins_cmd)
    assert ins_cmd.created_insert is not None
    tid = ins_cmd.created_insert.temp_id

    history.execute(EditStagedInsertCellCommand(state.staging, tid, "name", "Edited", state=state))
    staged = state.staging.get_staged_insert(tid)
    assert staged is not None and staged.values["name"] == "Edited"

    history.execute(RemoveStagedInsertCommand(state.staging, tid, state=state))
    assert state.staging.get_staged_insert(tid) is None

    # Undo remove -> restores insert row with edited value
    history.undo()
    restored = state.staging.get_staged_insert(tid)
    assert restored is not None and restored.values["name"] == "Edited"

    # Toggle delete on a persisted row and undo/redo
    rk = RowKey("users", (("id", 1),))
    history.execute(ToggleDeleteRowCommand(state.staging, rk, {"id": 1}, state=state))
    assert state.staging.get_row_status(rk) == RowChangeKind.DELETE
    history.undo()
    assert state.staging.get_row_status(rk) is None
    history.redo()
    assert state.staging.get_row_status(rk) == RowChangeKind.DELETE


def test_rollback_command_is_undoable() -> None:
    state = StateStore(AppConfig())
    history = CommandHistory()
    rk = RowKey("users", (("id", 1),))

    history.execute(EditCellCommand(state.staging, rk, "name", "A", "B", state=state))
    history.execute(InsertRowCommand(state.staging, "users", {"id": 2, "name": "C"}, state=state))
    assert state.staging.total_changes == 2

    rb = RollbackStagingCommand(state.staging, state=state)
    history.execute(rb)
    assert rb.discarded_count == 2
    assert state.staging.is_empty

    history.undo()
    assert state.staging.total_changes == 2
    assert state.staging.get_cell_override(rk, "name") == (True, "B")


def test_execute_sql_ddl_refreshes_schema_and_commit_clears_staging() -> None:
    conn = SQLiteConnection(":memory:")
    repo = SQLiteRepository(conn)
    state = StateStore(AppConfig())
    recorder = _EventRecorder()
    state.attach(recorder, EventKind.SCHEMA_CHANGED)
    history = CommandHistory()
    try:
        ddl_cmd = ExecuteSqlCommand(
            repo,
            "CREATE TABLE items (id INTEGER PRIMARY KEY, title TEXT)",
            state=state,
        )
        history.execute(ddl_cmd)
        assert not history.can_undo  # SQL execution is non-undoable
        assert any(t.name == "items" for t in state.schema_tree.tables)
        assert len(recorder.events) == 1

        history.execute(InsertRowCommand(state.staging, "items", {"id": 1, "title": "First"}))
        commit_cmd = CommitStagingCommand(repo, state.staging, state=state)
        history.execute(commit_cmd)
        assert state.staging.is_empty
        assert commit_cmd.result is not None
        assert commit_cmd.result.rows_affected == 1

        page = repo.fetch_table_page("items")
        assert page.rows == ((1, "First"),)
    finally:
        repo.close()
