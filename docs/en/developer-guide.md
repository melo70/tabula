# Tabula — Developer & Architecture Guide (English)

This guide is designed as an **educational deep dive into software architecture and object-oriented Python** using **Tabula** as a real-world case study. Every module, design pattern, safety invariant, and terminal rendering trick is explained from first principles alongside Mermaid diagrams and direct references to the codebase.

---

## Table of Contents

1. [Architectural Philosophy & Layering](#1-architectural-philosophy--layering)
2. [Module Map & Dependency Rules](#2-module-map--dependency-rules)
3. [Design Patterns Deep Dive](#3-design-patterns-deep-dive)
   - [3.1 Repository & Facade (`db/`)](#31-repository--facade-db)
   - [3.2 State Store & Observer (`core/state.py`, `patterns/observer.py`)](#32-state-store--observer-corestatepy-patternsobserverpy)
   - [3.3 Staging Transaction Engine (`core/transactions.py`)](#33-staging-transaction-engine-coretransactionspy)
   - [3.4 Command Pattern & Undo/Redo (`patterns/command.py`)](#34-command-pattern--undoredo-patternscommandpy)
   - [3.5 Strategy Pattern (`patterns/strategy.py`)](#35-strategy-pattern-patternsstrategypy)
   - [3.6 Factory Method (`patterns/factory.py`)](#36-factory-method-patternsfactorypy)
   - [3.7 Template Method & Composite (`ui/widgets/base.py`)](#37-template-method--composite-uiwidgetsbasepy)
4. [Safe Curses Rendering & Deterministic Layout](#4-safe-curses-rendering--deterministic-layout)
5. [End-to-End Runtime Flow (Keystroke to Commit)](#5-end-to-end-runtime-flow-keystroke-to-commit)
6. [Security, SQLite Pitfalls & Defensive Coding](#6-security-sqlite-pitfalls--defensive-coding)
7. [Headless Testing Architecture](#7-headless-testing-architecture)
8. [Extending Tabula (Cookbook)](#8-extending-tabula-cookbook)

---

## 1. Architectural Philosophy & Layering

A common failure mode in terminal (TUI) applications is **tight coupling**: mixing `sqlite3` queries, mutable application state, keyboard handling, and `curses.addstr()` calls inside one monolithic loop. That makes the program fragile on terminal resizes, impossible to unit test without a live TTY, and dangerous when mutating user data.

Tabula avoids this by enforcing four core engineering principles:

1. **Strict Acyclic Layering**: Lower layers (`db/`, `core/`) never import `curses` or anything from `ui/`. Only `ui/` and `app.py` know that a terminal exists.
2. **Single Source of Truth**: All UI selection, active tabs, grid pagination, and staged edits live inside `StateStore` (`src/tabula/core/state.py`). Widgets read from `StateStore`; they do not own duplicate copies of database state.
3. **Explicit State Transitions via Commands**: Every mutation to the staging buffer passes through a `Command` object (`src/tabula/patterns/command.py`), giving us deterministic Undo/Redo and auditability for free.
4. **Protocol-Based Abstraction for Testability**: Instead of binding `SafeRenderer` directly to CPython's C-extension `curses.window`, it depends on `WindowProtocol` (`typing.Protocol`). In production it receives `stdscr`; in tests it receives `MemoryWindow`—a pure-Python 2D character grid.

```mermaid
flowchart TD
    CLI["__main__.py\nCLI Argument Parsing & Demo Seeding"]
    App["app.py\nTabulaApp Controller & Event Loop"]

    subgraph UI["UI Layer (src/tabula/ui/)"]
        Layout["layout.py\nPure Geometry Calculator"]
        Renderer["renderer.py + theme.py\nSafeRenderer & Color Fallback"]
        KeyMap["keymap.py\nContext-Aware Key Dispatch"]
        Widgets["widgets/\nSchemaTree, SqlEditor, DataGrid, Inspector, StatusBar, Modal"]
    end

    subgraph Patterns["Patterns Layer (src/tabula/patterns/)"]
        Factory["factory.py\nPanelFactory & ModalFactory"]
        Command["command.py\nCommandHistory & Reversible Commands"]
        Strategy["strategy.py\nExport & DML Preview Strategies"]
        Observer["observer.py\nSubject & Observer Interfaces"]
    end

    subgraph Core["Core Domain Layer (src/tabula/core/)"]
        State["state.py\nStateStore (Single Source of Truth)"]
        Events["events.py\nTyped Immutable Events"]
        Tx["transactions.py\nStagingBuffer, RowKey, CommitPreview"]
    end

    subgraph DB["SQLite Data Layer (src/tabula/db/)"]
        Repo["repository.py\nSQLiteRepository Facade"]
        Intro["introspection.py\nSchemaIntrospector (PRAGMAs)"]
        Conn["connection.py\nSQLiteConnection & Quoting"]
    end

    CLI --> App
    App --> UI
    App --> Patterns
    App --> Core
    App --> DB
    Widgets --> Renderer
    Widgets --> State
    Factory --> Widgets
    Command --> State
    Command --> Repo
    Strategy --> Tx
    Strategy --> Conn
    State --> Observer
    State --> Events
    State --> Tx
    Repo --> Intro
    Repo --> Conn
    Repo --> Tx
    Intro --> Conn
    Tx --> Conn
```

> **Educational takeaway:** Notice that arrows flow strictly **downward**. `db/` has zero knowledge of `ui/`, and `core/transactions.py` has zero knowledge of `curses`. This means you could swap the `curses` frontend for a Web UI or REST API without changing a single line of `core/` or `db/`.

---

## 2. Module Map & Dependency Rules

| Package | Responsibility | Imports `curses`? | Imports `sqlite3`? |
|---|---|---|---|
| `tabula.config` | Immutable `AppConfig` & `LayoutLimits` dataclasses | No | No |
| `tabula.db` | Connection management, SQL quoting, PRAGMAs, paging, atomic batches | No | Yes (`connection.py` only!) |
| `tabula.core` | Events, centralized `StateStore`, `StagingBuffer` & SQL compiler | No | No |
| `tabula.patterns` | Reusable GoF patterns (`Observer`, `Command`, `Strategy`, `Factory`) | No (except `factory.py` imports widgets) | No |
| `tabula.ui` | Layout math, safe renderer, color theme, keymap, widgets & modals | Yes | No |
| `tabula.app` | Application controller connecting input -> commands -> state -> render | Yes | No |

Notice one subtle detail: **only `src/tabula/db/connection.py` imports `sqlite3` directly**. Isolating the database driver to a single module is a textbook **Adapter / Facade** practice—every SQLite exception (`sqlite3.OperationalError`, etc.) is normalized there into domain exceptions (`DatabaseLockedError`, `ReadOnlyDatabaseError`, `SQLiteError`).

---

## 3. Design Patterns Deep Dive

### 3.1 Repository & Facade (`db/`)

**Problem:** Raw `sqlite3` mixes connection lifecycle, implicit Python transaction magic, PRAGMA parsing, identifier escaping, and pagination SQL.

**Solution:** Split responsibilities across three collaborating classes where `SQLiteRepository` acts as the **Facade + Repository** exposed to the rest of the application.

```mermaid
classDiagram
    class SQLiteConnection {
        -str _db_path
        -bool _read_only
        -Connection _conn
        +execute(sql, params) Cursor
        +fetchall(sql, params) list~Row~
        +fetchone(sql, params) Row
        +begin_immediate()
        +commit()
        +rollback()
        +pragma_table_info(table) list~Row~
        +pragma_foreign_key_list(table) list~Row~
        +pragma_index_list(table) list~Row~
        +pragma_integrity_check() list~str~
        +get_metrics() DbMetrics
    }

    class SchemaIntrospector {
        -SQLiteConnection _conn
        +load_schema_tree(include_internal) SchemaTree
        +get_table_details(name) TableDetails
        +table_has_rowid(table_name) bool
        +count_rows(name) int
        +run_integrity_check() list~str~
    }

    class SQLiteRepository {
        -SQLiteConnection _conn
        -SchemaIntrospector _introspector
        +fetch_table_page(table, limit, offset, order_by, order_desc, where_clause) QueryResult
        +execute_sql(sql, params) QueryResult
        +execute_transaction_batch(statements) BatchExecutionResult
        +load_schema_tree(include_internal) SchemaTree
        +get_table_details(name) TableDetails
    }

    SQLiteRepository --> SQLiteConnection : "delegates queries & tx"
    SQLiteRepository --> SchemaIntrospector : "delegates metadata"
    SchemaIntrospector --> SQLiteConnection : "runs PRAGMAs"
```

#### Key Implementation Details to Study

1. **Why `isolation_level = None` in `SQLiteConnection._open_connection()`?**
   Python's `sqlite3` module tries to be helpful by automatically issuing hidden `BEGIN` statements before DML (`INSERT`/`UPDATE`/`DELETE`), but *not* before DDL (`CREATE`/`ALTER`), and it can raise `OperationalError: cannot start a transaction within a transaction` when you explicitly issue `BEGIN IMMEDIATE`. Setting `isolation_level = None` puts `sqlite3` in autocommit mode so Tabula owns 100% of transaction boundaries (`BEGIN IMMEDIATE` -> statements -> `COMMIT` / `ROLLBACK`).
2. **Enforcing True Read-Only Mode**:
   When `--read-only` is passed on a file path, `SQLiteConnection` does two things:
   - Opens via SQLite URI `file:<url-encoded-path>?mode=ro` (OS/VFS-level protection).
   - Executes `PRAGMA query_only = ON` (engine-level protection, which also works for `:memory:` databases!).
3. **Detecting `WITHOUT ROWID` and Tracking Row Identity (`RowKey`)**:
   In `SchemaIntrospector.table_has_rowid()`, rather than relying on fragile DDL regexes alone, Tabula probes SQLite directly with `SELECT _rowid_ FROM "tbl" LIMIT 0`.
   Then, in `SQLiteRepository.fetch_table_page()`:
   - If the table has an explicit `PRIMARY KEY` (single or composite), `RowKey` stores `(pk_col, value)` pairs.
   - If the table has no explicit `PRIMARY KEY` but supports `_rowid_`, `fetch_table_page` prepends `_rowid_ AS "__tabula_rowid__"` to the `SELECT` list, extracts the rowid into `RowKey(..., uses_rowid=True)`, and strips it from the visible grid columns so the user sees only real columns while edits remain row-accurate!
   - Views have `is_editable = False` and `row_key = None`.

---

### 3.2 State Store & Observer (`core/state.py`, `patterns/observer.py`)

**Problem:** When the user runs a `CREATE TABLE` query in `[2] SQL`, `[1] Schema` must rebuild its flattened tree rows without `ExecuteSqlCommand` holding a direct reference to `SchemaTreeWidget`.

**Solution:** `StateStore` inherits from `Subject` (`patterns/observer.py`). Panels inherit from `Observer` (`ui/widgets/base.py`) and auto-attach in `Panel.__init__()`.

```mermaid
classDiagram
    class Subject {
        -_observers: dict
        -_callbacks: dict
        +attach(observer, kind)
        +detach(observer, kind)
        +subscribe(callback, kind)
        +notify(event)
    }

    class Observer {
        <<abstract>>
        +on_event(event)*
    }

    class StateStore {
        +active_panel: PanelId
        +zoomed_panel: PanelId
        +schema_tree: SchemaTree
        +grid: GridState
        +staging: StagingBuffer
        +sql_tabs: list~SqlTabState~
        +set_active_panel(panel)
        +set_schema_tree(tree, reason)
        +apply_query_result(result)
        +notify_staging_changed(action)
    }

    class Panel {
        <<abstract>>
        +on_event(event)
    }

    class SchemaTreeWidget {
        +on_event(event)
        +rebuild()
    }

    Subject <|-- StateStore
    Observer <|.. Panel
    Panel <|-- SchemaTreeWidget
    Subject --> Observer : "notifies"
```

#### Educational Python Tip: Frozen Dataclass Inheritance (`core/events.py`)

In `src/tabula/core/events.py`, every event inherits from a frozen base `Event` class that exposes a `kind: EventKind` discriminator. In Python dataclasses, if a base class field has a default value and a subclass adds non-default fields, Python raises `TypeError: non-default argument follows default argument`.

Tabula solves this cleanly with `field(default=..., init=False)`:

```python
@dataclass(frozen=True)
class Event:
    kind: EventKind = field(init=False)

@dataclass(frozen=True)
class SchemaChangedEvent(Event):
    reason: str = ""
    kind: EventKind = field(default=EventKind.SCHEMA_CHANGED, init=False)
```

Because `init=False` removes `kind` from `__init__` parameters, subclasses can freely define required positional fields while guaranteeing every instance carries its immutable `EventKind` tag.

---

### 3.3 Staging Transaction Engine (`core/transactions.py`)

`StagingBuffer` is the heart of Tabula's DBeaver-style safety model. It maintains three independent in-memory structures:

1. `_updates: dict[RowKey, dict[str, CellChange]]` — maps a persisted row's `RowKey` to modified columns, storing both `old_value` (persisted DB baseline) and `new_value`.
2. `_inserts: dict[int, StagedInsert]` — newly added rows indexed by an internal monotonic `temp_id`.
3. `_deletes: dict[RowKey, StagedDelete]` — persisted rows marked for deletion.

```mermaid
flowchart TD
    Stage["StagingBuffer"] --> Deletes["1. Compile DELETEs\n(for each RowKey in _deletes)"]
    Deletes --> Updates["2. Compile UPDATEs\n(for each RowKey in _updates\nSKIP if RowKey in _deletes)"]
    Updates --> Inserts["3. Compile INSERTs\n(for each StagedInsert in _inserts\nsorted by temp_id)"]
    Inserts --> Warnings["Collect Warnings\n(_rowid_ fallback, bulk delete >= 10)"]
    Warnings --> Preview["CommitPreview\nBEGIN IMMEDIATE; ... COMMIT;"]
```

#### Subtle Engineering Decisions in `StagingBuffer`

- **Why `DELETE -> UPDATE -> INSERT` order?**
  Suppose a user marks row `id = 5` for deletion and stages a brand-new row also with `id = 5` (or reuses a `UNIQUE` email/slug). Running `INSERT` first would fail with `UNIQUE constraint failed`! Executing `DELETE` first, then `UPDATE`, then `INSERT` prevents unnecessary constraint collisions inside the transaction.
- **Why skip `UPDATE` if the row is in `_deletes`?**
  If a user edits a cell on row 1 and later decides to delete row 1, executing an `UPDATE` before `DELETE` is wasted work and could even fail a `CHECK` constraint on a row that is being deleted anyway.
- **Type-Aware Revert Detection**:
  In `stage_update()`, Tabula checks `new_value == base_original and type(new_value) is type(base_original)`. Why check `type(...)` too? Because in Python `1 == True` and `0 == False` and `1 == 1.0`! Checking both value and exact type ensures `1` vs `1.0` isn't silently swallowed, while typing back the exact original value automatically cleans the `[~]` dirty flag.
- **Quote-Aware Placeholder Rendering (`SqlStatement.render_literal_sql`)**:
  When generating the human-readable SQL preview, you must **never** do `sql.replace("?", literal, 1)`! If a table/column name or string literal inside the SQL already contains a `?` character, naive `.replace()` corrupts the query. `render_literal_sql()` implements a mini state-machine scanner that tracks single-quoted (`'...'` with `''` escapes) and double-quoted (`"..."` with `""` escapes) regions and substitutes only unquoted `?` bind placeholders.

---

### 3.4 Command Pattern & Undo/Redo (`patterns/command.py`)

**Problem:** Users expect `u` (Undo) and `U` (Redo) across cell edits, row insertions, delete toggles, and even accidental staging rollbacks—while committed SQLite transactions must *not* pretend to be undoable in memory.

**Solution:** Encapsulate every operation in a `Command` subclass managed by `CommandHistory`.

```mermaid
classDiagram
    class Command {
        <<abstract>>
        +description: str
        +is_undoable: bool
        +execute()*
        +undo()*
    }

    class CommandHistory {
        -_undo_stack: list~Command~
        -_redo_stack: list~Command~
        -_max_depth: int
        +execute(command)
        +undo() Command
        +redo() Command
        +clear()
    }

    class EditCellCommand {
        -_previous_change: CellChange
        +execute()
        +undo()
    }

    class InsertRowCommand {
        -_created: StagedInsert
        +execute()
        +undo()
    }

    class ToggleDeleteRowCommand {
        -_was_deleted: bool
        +execute()
        +undo()
    }

    class RollbackStagingCommand {
        -_snapshot: tuple
        +execute()
        +undo()
    }

    class CommitStagingCommand {
        +is_undoable = False
        +execute()
    }

    class ExecuteSqlCommand {
        +is_undoable = False
        +execute()
    }

    CommandHistory o-- Command
    Command <|-- EditCellCommand
    Command <|-- InsertRowCommand
    Command <|-- ToggleDeleteRowCommand
    Command <|-- RollbackStagingCommand
    Command <|-- CommitStagingCommand
    Command <|-- ExecuteSqlCommand
```

#### How `Undo` / `Redo` Stays Exact

1. `EditCellCommand` saves `_previous_change` returned by `staging.stage_update()`. If the cell was previously clean (`None`), `undo()` removes it; if the cell already had an earlier staged edit (`"Bob"` -> `"Charlie"`), `undo()` restores `"Bob"` instead of wiping the cell!
2. `InsertRowCommand` preserves `self._created.temp_id`. If undone and then redone, it re-inserts the row with the **same `temp_id`**, so subsequent `EditStagedInsertCellCommand` entries on the redo stack still point to the right row!
3. `RollbackStagingCommand` combines the **Command** pattern with a lightweight **Memento** (`staging.snapshot()` / `staging.restore_snapshot()`), so even pressing `R` to wipe all staged changes can be undone immediately with `u`!
4. `CommitStagingCommand` sets `is_undoable = False`, and `TabulaApp` clears `CommandHistory` upon a successful `COMMIT` because the persisted database state has moved forward.

---

### 3.5 Strategy Pattern (`patterns/strategy.py`)

Tabula uses the **Strategy** pattern in two places to uphold the **Open/Closed Principle** (open for extension, closed for modification):

```mermaid
classDiagram
    class ExportStrategy {
        <<abstract>>
        +format_name: str
        +file_extension: str
        +export(columns, rows, table_name)* str
    }

    class CsvExportStrategy
    class TsvExportStrategy
    class JsonExportStrategy
    class SqlInsertExportStrategy

    class ExportStrategyRegistry {
        -_strategies: dict~str, ExportStrategy~
        +register(strategy)
        +get(format_name) ExportStrategy
        +list_formats() list~str~
    }

    class DmlPreviewStrategy {
        <<abstract>>
        +name: str
        +render_script(statements)* str
    }

    class ParameterizedSqlDmlStrategy
    class InlineLiteralSqlDmlStrategy

    ExportStrategy <|-- CsvExportStrategy
    ExportStrategy <|-- TsvExportStrategy
    ExportStrategy <|-- JsonExportStrategy
    ExportStrategy <|-- SqlInsertExportStrategy
    ExportStrategyRegistry o-- ExportStrategy

    DmlPreviewStrategy <|-- ParameterizedSqlDmlStrategy
    DmlPreviewStrategy <|-- InlineLiteralSqlDmlStrategy
```

- `ExportModal` never hardcodes `if fmt == "CSV": ... elif fmt == "JSON": ...`. It asks `ExportStrategyRegistry.list_formats()` and delegates serialization to `registry.get(choice).export(...)`.
- `CommitPreviewModal` holds both `DmlPreviewStrategy` implementations and cycles between them when the user presses `p`.

---

### 3.6 Factory Method (`patterns/factory.py`)

`PanelFactory` and `ModalFactory` centralize object creation:
- `PanelFactory.create_panel(PanelId)` guarantees every panel receives the shared `StateStore` and registers cleanly.
- `ModalFactory` provides semantic constructors (`create_cell_editor`, `create_filter_input`, `create_commit_preview`, `create_error`, `create_help`) so `TabulaApp` never constructs raw modal widgets with duplicated formatting boilerplate.

---

### 3.7 Template Method & Composite (`ui/widgets/base.py`)

Every dashboard panel inherits from `Panel(Widget, Observer)`:

```mermaid
classDiagram
    class Widget {
        <<abstract>>
        +render(renderer, rect, focused)*
    }

    class CompositeWidget {
        -_children: list
        +add_child(widget, rect, focused)
        +render(renderer, rect, focused)
    }

    class Panel {
        <<abstract>>
        +title: str*
        +right_badge() str
        +render(renderer, rect, focused)
        #_render_content(renderer, inner, focused)*
    }

    class SchemaTreeWidget
    class SqlEditorWidget
    class DataGridWidget
    class InspectorWidget

    Widget <|-- CompositeWidget
    Widget <|-- Panel
    CompositeWidget o-- Widget
    Panel <|-- SchemaTreeWidget
    Panel <|-- SqlEditorWidget
    Panel <|-- DataGridWidget
    Panel <|-- InspectorWidget
```

- **Template Method (`Panel.render`)**: Handles the invariant framing algorithm—checking minimum dimensions, appending `| ZOOM` to the badge if zoomed, drawing the `btop`-style titled border via `renderer.draw_titled_box()`, computing the inset `inner` `Rect`, and then calling the abstract hook `_render_content(renderer, inner, focused)`. Subclasses only care about drawing their own content inside `inner`.
- **Composite (`CompositeWidget`)**: `TabulaApp.render_frame()` assembles visible panels into a `CompositeWidget` and renders the entire workspace uniformly.

---

## 4. Safe Curses Rendering & Deterministic Layout

### Why Raw `curses` Crashes in Real Terminals

Writing TUI apps with raw `curses` is notorious for raising unhandled `curses.error` exceptions in four common scenarios:
1. Writing to the **very last cell** `(height - 1, width - 1)` of the terminal (curses attempts to advance the hardware cursor past the bottom-right corner and throws `curses.error`).
2. Writing a string longer than the remaining width on a resized terminal.
3. Embedding `\n`, `\r`, or control characters inside cell strings (which shifts subsequent output onto unintended rows).
4. Calling `curses.start_color()` / `curses.curs_set(0)` on monochrome or dumb terminals (`TERM=dumb`).

### How `SafeRenderer` and `LayoutEngine` Achieve `btop` Closed-Junction Aesthetics (`renderer.py`, `layout.py`)

1. **Rounded Corners & Shared Zero-Gap Borders**: In `LayoutEngine.compute()`, the left (`Schema`) and right (`SQL`/`Inspector` + `Grid`) panels **share** the exact same divider column (`split_x`) and horizontal divider row (`split_y`), eliminating double walls (`││`) and visual gaps.
2. **Focus Painting + Junction Stitching (`LayoutRects.render_junctions`)**: `TabulaApp.render_frame()` draws unfocused panels first and the focused panel **last** (so `BORDER_ACTIVE` cleanly wins along shared edges), then stitches the 4 exact intersection cells with `┬`, `┴`, `├`, `┤`. Likewise, `DataGridWidget` uses `draw_closed_h_divider()` to close its header separator into the panel frame (`├────┼────┤`).
3. **13 Themes + Atomic JSON Persistence (`theme.py`, `config.py`)**: Every `ThemePalette` defines both 256-color and 8-color specs plus monochrome fallback. `Theme.set_theme()` re-initializes `curses.init_pair()` live (powering real-time preview inside `ThemePickerModal`), while `ConfigStore` persists atomically (`.tmp` + `replace()`) to `~/.config/tabula/config.json`.
4. **Extended Key Decoding (`Ctrl+Enter`, `Shift`/`Ctrl`/`Alt+Arrows`)**: `_curses_main` enables `curses.raw()` (letting `Ctrl+C`/`S`/`X`/`V`/`Z`/`L` reach the editor cleanly instead of triggering TTY signals/XON-XOFF) and `curses.nonl()` (separating `Enter = 13` from `Ctrl+J = 10`), while `_read_key()` decodes ANSI CSI-u/xterm sequences (`[13;5u`, `[27;5;13~`, `[1;2A..D`, `[1;3A..B`, `[1;5C..D`) via non-blocking peek.
5. **Defensive Curses Guards**: `sanitize_single_line()` strips control characters, `put_str()` subtracts 1 column on the final row to avoid the `(height-1, width-1)` trap, and every `addstr()` is guarded against `curses.error`.

### Pure Layout Geometry (`src/tabula/ui/layout.py`)

`LayoutEngine.compute(height, width, zoomed_panel)` is a pure function with zero side effects:

```mermaid
flowchart LR
    Input["Input: (height, width, zoomed_panel)"] --> Check{"height < 18\nor width < 60?"}
    Check -- "Yes" --> Small["too_small = True\nRender friendly resize warning"]
    Check -- "No" --> Zoom{"zoomed_panel\nis not None?"}
    Zoom -- "Yes" --> Full["zoom_rect = (1, 0, height-2, width)\nActive panel fills body"]
    Zoom -- "No" --> Split["Dashboard Split:\nleft_w = clamp(25% of width, 20..40)\ntop_right_h = clamp(42% of body_h, 7..body_h-7)\nbottom_right_h = body_h - top_right_h"]
```

Because `LayoutEngine` depends only on integers and returns frozen `Rect(y, x, height, width)` values, invariants like *no overlap*, *full coverage*, and *non-negative dimensions* are verified exhaustively in `tests/test_layout.py`.

---

## 5. End-to-End Runtime Flow (Keystroke to Commit)

The sequence diagram below traces a complete real user interaction—editing a cell in `[3] Grid` and committing it via the Commit Preview modal:

```mermaid
sequenceDiagram
    actor User
    participant App as TabulaApp
    participant KeyMap as KeyMap
    participant Modal as InputModal / CommitPreviewModal
    participant Hist as CommandHistory
    participant State as StateStore / StagingBuffer
    participant Repo as SQLiteRepository

    User->>App: Press 'e' on Grid cell
    App->>KeyMap: resolve('e', GRID)
    KeyMap-->>App: Action.EDIT_CELL
    App->>Modal: ModalFactory.create_cell_editor(...)
    User->>App: Type "Alice" + Enter
    App->>Modal: handle_key(Enter)
    Modal-->>App: ModalResult(confirmed=True, value="Alice")
    App->>Hist: execute(EditCellCommand)
    Hist->>State: staging.stage_update(row_key, col, orig, "Alice")
    State-->>App: notify(TransactionChangedEvent)

    User->>App: Press 'c' (Commit Preview)
    App->>State: staging.build_commit_preview()
    State-->>App: CommitPreview(statements, warnings, script)
    App->>Modal: ModalFactory.create_commit_preview(preview)
    User->>App: Press 'y' (Confirm Commit)
    App->>Modal: handle_key('y')
    Modal-->>App: ModalResult(confirmed=True)
    App->>Hist: execute(CommitStagingCommand)
    Hist->>Repo: execute_transaction_batch(statements)
    Repo->>Repo: BEGIN IMMEDIATE -> execute(?) -> COMMIT
    Repo-->>Hist: BatchExecutionResult(rows_affected=1)
    Hist->>State: staging.rollback() & notify(commit)
    App->>App: history.clear() & refresh_schema()
```

---

## 6. Security, SQLite Pitfalls & Defensive Coding

1. **SQL Injection Prevention**:
   - **Identifiers** (table names, column names, index names) cannot be bound with `?` in SQLite. Tabula passes every identifier through `quote_ident(name)` (`src/tabula/db/connection.py`), which rejects NUL bytes (`\x00`), doubles embedded `"` into `""`, and wraps the result in `"..."`.
   - **Values** in `INSERT`, `UPDATE`, `DELETE`, `LIMIT`, and `OFFSET` are always bound via `?` parameters.
   - **Sort column validation**: `fetch_table_page()` checks `order_by in col_names` against actual `PRAGMA table_info` columns before generating `ORDER BY`.
2. **Lock Contention Handling**:
   - `PRAGMA busy_timeout` is configured from `--timeout`.
   - `BEGIN IMMEDIATE` acquires the SQLite RESERVED write lock at transaction start rather than mid-transaction (preventing SQLite's infamous `SQLITE_BUSY` deadlock upgrade failure where `busy_timeout` is ignored).
   - Any `OperationalError` containing `"locked"` or `"busy"` is converted to `DatabaseLockedError` and presented cleanly in an error modal without losing the user's staged changes!
3. **Instant `Esc` Key Response**:
   - Traditional `curses` waits 1000ms after receiving `Esc` (`27`) to check for ANSI escape sequences. `TabulaApp.run()` sets `os.environ.setdefault("ESCDELAY", "25")` before `curses.wrapper()` so closing modals and exiting SQL insert mode feels instantaneous.

---

## 7. Headless Testing Architecture

A key non-functional requirement of Tabula is that **all staging logic, SQL compilation, introspection, layout math, and UI rendering must be testable without a real TTY**.

- `tests/test_transactions.py`: Verifies identifier escaping, revert-to-original cleanup, `DELETE -> UPDATE -> INSERT` ordering, `_rowid_` warnings, atomic commit & constraint-failure rollback, and `--read-only` enforcement.
- `tests/test_introspection.py`: Tests `sqlite_master` categorization, internal table filtering, `PRAGMA` columns/FKs/indexes/triggers, `WITHOUT ROWID`, paging/sorting/filtering, and `classify_sql`.
- `tests/test_layout.py`: Verifies dashboard split invariants, small-terminal fallback, zoom mode, and `SafeRenderer` edge/overflow clipping via `MemoryWindow`.
- `tests/test_command_undo_redo.py`: Tests multi-step Undo/Redo stacks, Observer notifications, undoable rollbacks, and DDL-triggered schema refresh.
- `tests/test_strategies_and_ui.py`: Verifies all four export strategies and drives a full headless `TabulaApp` session rendering into `MemoryWindow`.
- `examples/create_sample_db.py` & `examples/sample_store.sqlite`: Reproducible retail fixture exercising every SQLite edge case Tabula supports—composite joins (`v_sales_summary`, `v_product_revenue`), foreign-key rules (`ON DELETE CASCADE` / `RESTRICT`), `CHECK` constraints, `AFTER UPDATE` triggers (`trg_products_price_audit`, `trg_sales_status_audit`), multi-page grids (`sale_items`), `WITHOUT ROWID` (`app_settings`), and PK-less `_rowid_` tables (`audit_log`)—verified automatically in `tests/test_sample_db.py`.

Run the entire suite with:

```bash
PYTHONPATH=src pytest -v
```

---

## 8. Extending Tabula (Cookbook)

### Adding a New Export Format (e.g. Markdown Table)

1. Subclass `ExportStrategy` in `src/tabula/patterns/strategy.py`:
   ```python
   class MarkdownExportStrategy(ExportStrategy):
       @property
       def format_name(self) -> str:
           return "MD"

       @property
       def file_extension(self) -> str:
           return ".md"

       def export(self, columns, rows, *, table_name=None) -> str:
           header = "| " + " | ".join(columns) + " |"
           sep = "| " + " | ".join("---" for _ in columns) + " |"
           body = [
               "| " + " | ".join("" if v is None else str(v) for v in row) + " |"
               for row in rows
           ]
           return "\n".join([header, sep, *body]) + "\n"
   ```
2. Register it inside `ExportStrategyRegistry.__init__()`.
3. `ExportModal` automatically picks up the new format—zero UI changes required!

### Adding a New Reversible Editing Command

1. Subclass `Command` in `src/tabula/patterns/command.py`, implementing `description`, `execute()`, and `undo()`.
2. Store only the minimal delta needed to revert `execute()` cleanly.
3. Dispatch it from `TabulaApp` via `self.history.execute(MyNewCommand(...))`.
4. Add a unit test in `tests/test_command_undo_redo.py` verifying `execute -> undo -> redo` idempotence.
