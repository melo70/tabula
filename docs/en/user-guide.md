# Tabula — User Guide (English)

Welcome to **Tabula**, a fast, zero-dependency SQLite browser and safe staging editor for the terminal. Built strictly on Python's standard library (`curses` + `sqlite3`), Tabula gives you a `btop`-inspired multi-panel dashboard and a DBeaver-style staging workflow so you can inspect schemas, browse data, and review every `INSERT`, `UPDATE`, and `DELETE` before committing it to disk.

---

## Table of Contents

1. [Requirements & Installation](#1-requirements--installation)
2. [Launching Tabula & CLI Options](#2-launching-tabula--cli-options)
3. [Dashboard Overview](#3-dashboard-overview)
4. [Working with Each Panel](#4-working-with-each-panel)
5. [Safe Staging & Commit Preview Workflow](#5-safe-staging--commit-preview-workflow)
6. [Exporting Data](#6-exporting-data)
7. [Complete Keybindings Reference](#7-complete-keybindings-reference)
8. [Troubleshooting](#8-troubleshooting)

---

## 1. Requirements & Installation

- **Python 3.11+** (with built-in `curses` and `sqlite3` modules)
- **Zero runtime dependencies**: nothing needs to be downloaded or installed from PyPI.

### Run Directly from Source

```bash
PYTHONPATH=src python3 -m tabula path/to/database.sqlite
```

### Install Locally (Optional)

```bash
pip install -e .
tabula path/to/database.sqlite
```

### Try Immediately with the Built-In Demo Database

If you want to explore Tabula without touching any real database file:

```bash
PYTHONPATH=src python3 -m tabula --demo
```

This creates an in-memory SQLite database pre-populated with tables (`users`, `projects`, `tasks`), foreign keys, an index, a view (`open_tasks_view`), and a trigger.

---

## 2. Launching Tabula & CLI Options

```text
python3 -m tabula [db_path] [options]
```

| Option | Short | Default | Description |
|---|---|---|---|
| `db_path` | — | `:memory:` | Path to a SQLite file, SQLite URI (`file:...`), or `:memory:`. |
| `--read-only` | `-r` | `False` | Opens the file with `?mode=ro` and enforces `PRAGMA query_only = ON`. All writes and DDL are blocked. |
| `--ascii` | — | `False` | Uses plain ASCII characters (`+`, `-`, `|`) for borders instead of Unicode box-drawing characters. Useful for legacy SSH terminals. |
| `--monochrome` | — | `False` | Disables curses color pairs and uses bold/reverse/underline attributes only. |
| `--page-size N` | — | `50` | Number of rows fetched per page in the Data Grid. |
| `--timeout SEC` | — | `5.0` | SQLite busy/lock wait timeout in seconds (`PRAGMA busy_timeout`). |
| `--show-internal` | — | `False` | Displays internal `sqlite_*` tables (such as `sqlite_sequence`) in the Schema Browser. |
| `--demo` | — | `False` | Populates an in-memory demo database (only valid when `db_path` is `:memory:`). |
| `--version` | — | — | Prints the Tabula version and exits. |

### Common Launch Examples

```bash
# Open a production SQLite file safely in read-only mode
PYTHONPATH=src python3 -m tabula /var/lib/app/prod.sqlite --read-only

# Use ASCII borders and monochrome attributes over a minimal SSH terminal
PYTHONPATH=src python3 -m tabula app.db --ascii --monochrome

# Wait up to 15 seconds if another process holds a write lock
PYTHONPATH=src python3 -m tabula app.db --timeout 15 --page-size 100
```

---

## 3. Dashboard Overview

Tabula organizes the terminal into a dense, keyboard-first dashboard with four logical panels, a top metrics bar, and a bottom contextual keybinding bar:

```mermaid
flowchart TD
    Top["Top Status Bar: TABULA | DB Path | RW/RO | CLEAN / STAGED: N | SQLite Version & Size"]
    subgraph Body["Workspace Body"]
        direction LR
        Left["[1] Schema Tree\nTables, Views, Indexes, Triggers"]
        subgraph Right["Right Workspace"]
            direction TB
            TopRight["Top-Right Multi-Tab Area\n[2] SQL Editor  <->  [4] Inspector"]
            BottomRight["[3] Data Grid\nPaginated Rows + Staging Highlights"]
        end
    end
    Bottom["Bottom Bar: Contextual Keybindings & Status / Error Notifications"]

    Top --> Body
    Body --> Bottom
```

### Navigating Panels & Zoom Mode

- Press **`1`**, **`2`**, **`3`**, or **`4`** at any time (when not typing inside a modal or SQL insert mode) to jump straight to **Schema**, **SQL**, **Grid**, or **Inspector**.
- Press **`Tab`** / **`Shift-Tab`** to cycle forward and backward through all four panels.
- Press **`z`** to **zoom** (maximize) the active panel to fill the entire workspace body; press **`z`** again to restore the split layout.
- If the terminal is resized below the minimum readable size (`60x18`), Tabula gracefully displays a resize warning without crashing.

---

## 4. Working with Each Panel

### `[1]` Schema Tree

Displays all objects discovered from `sqlite_master` grouped into four collapsible categories: **Tables**, **Views**, **Indexes**, and **Triggers**, along with exact row counts next to tables and views.

- **`j` / `k`** or **`Up` / `Down`**: Move selection.
- **`Enter`**:
  - On a **table** or **view**: loads its data into `[3] Grid` and its metadata into `[4] Inspector`.
  - On an **index** or **trigger**: opens its DDL directly in `[4] Inspector`.
  - On a **category header**: expands or collapses that section.
- **`Space`**, **`h`** (collapse), **`l`** (expand): Fold/unfold categories.
- **`i`**: Toggle visibility of internal SQLite objects (`sqlite_sequence`, `sqlite_stat1`, etc.).
- **`r`**: Refresh the schema tree and active table data from disk.

### `[2]` Multi-Tab SQL Editor

Write and execute arbitrary SQLite queries across multiple independent tabs.

- **Two Modes (Vim-inspired)**:
  - **NORMAL mode** (default): navigate tabs (`[` / `]`), open a new tab (`t`), close the current tab (`w`), browse session query history (`p` / `n`), or press **`e`** / **`i`** / **`Enter`** to start typing.
  - **INSERT mode**: type SQL freely with multi-line editing, `Tab` (2-space indent), `Backspace`, `Delete`, `Home`/`End`, and lightweight syntax highlighting for SQL keywords, string literals, and `--` comments. Press **`Esc`** to return to NORMAL mode.
- **Executing SQL**: Press **`F5`** or **`Ctrl+R`** in either mode.
  - `SELECT` / `WITH` / `PRAGMA` statements populate `[3] Grid` with the query result and display execution time in milliseconds.
  - DDL statements (`CREATE`, `ALTER`, `DROP`, `VACUUM`) automatically trigger a full refresh of `[1] Schema`.
  - Write and DDL statements are blocked automatically if Tabula was launched with `--read-only`.

### `[3]` Data Grid

A high-density tabular viewer and safe staging editor.

- **Navigation**: `h`/`j`/`k`/`l` or arrow keys; `g`/`Home` (first row), `G`/`End` (last row).
- **Pagination**: `n` / `PgDn` (next page), `p` / `PgUp` (previous page).
- **Sorting**: Press **`s`** on any column to cycle `ASC (▲)` -> `DESC (▼)` -> `OFF`.
- **Filtering (`WHERE`)**: Press **`/`** to enter a SQLite `WHERE` expression (for example: `priority = 1 AND done = 0`). Press **`\`** to clear the filter.
- **Staging Edits**:
  - **`e`** or **`Enter`**: Edit the active cell in a modal dialog. Press **`Ctrl+N`** inside the input box to toggle SQL `NULL`.
  - **`a`**: Append a new staged `INSERT` row (`[+]`) at the bottom of the grid, then press `e` on each column to populate it.
  - **`d`**: Mark/unmark a persisted row for `DELETE` (`[-]`), or remove a newly staged `INSERT` row.
  - **`u` / `U`**: Undo / Redo staged changes step by step.

### `[4]` Structure & DDL Inspector

Inspects SQLite `PRAGMA` metadata for the selected object across five sub-tabs:

1. **Columns** (`PRAGMA table_info`): primary key position, name, declared type, nullability, default value, row count, and `rowid` / `WITHOUT ROWID` status.
2. **Indexes** (`PRAGMA index_list` + `PRAGMA index_info`): uniqueness, origin (`c`, `u`, `pk`), and indexed columns.
3. **Foreign Keys** (`PRAGMA foreign_key_list`): referenced table/column and `ON DELETE` / `ON UPDATE` rules.
4. **Triggers**: trigger names and SQL definitions attached to the table.
5. **DDL**: raw `CREATE ...` definition stored in `sqlite_master`.

- Switch sub-tabs with **`h` / `l`** or **`[` / `]`**.
- Scroll vertically with **`j` / `k`** or **`PgUp` / `PgDn`**.
- Press **`I`** (capital `i`) from anywhere to run `PRAGMA integrity_check` and view the report in a modal.

---

## 5. Safe Staging & Commit Preview Workflow

Unlike raw SQL shells where a mistyped `UPDATE` or `DELETE` immediately mutates the file, Tabula keeps all grid edits in memory until you review and confirm them.

```mermaid
stateDiagram-v2
    [*] --> Clean: "Table loaded from SQLite"
    Clean --> Staged: "Edit cell (e) / Add row (a) / Mark delete (d)"
    Staged --> Staged: "More edits, Undo (u), Redo (U)"
    Staged --> PreviewModal: "Press c (Commit Preview)"
    PreviewModal --> Staged: "Press Esc or n (Cancel)"
    PreviewModal --> Committed: "Press Enter or y (BEGIN IMMEDIATE ... COMMIT)"
    PreviewModal --> Staged: "SQLite constraint/lock error (Automatic ROLLBACK)"
    Staged --> Clean: "Press R (Rollback staging, undoable with u)"
    Committed --> Clean: "Grid & Schema refreshed"
```

### Visual Markers in the Grid

| Marker | Meaning | Behavior on Commit |
|---|---|---|
| *(blank)* | Unchanged persisted row | No SQL generated |
| `[~]` | Persisted row with modified cell(s) | Generates parameterized `UPDATE ... SET ... WHERE ...` |
| `[+]` | Newly added row in memory | Generates parameterized `INSERT INTO ... VALUES (...)` |
| `[-]` | Persisted row marked for deletion | Generates parameterized `DELETE FROM ... WHERE ...` (supersedes any `[~]` edits on the same row) |

### Inside the Commit Preview Modal (`c`)

Before writing a single byte to SQLite, Tabula shows:
- Total rows impacted (`INSERT`, `UPDATE`, `DELETE` counts).
- **Safety warnings**, such as tables without an explicit `PRIMARY KEY` (where Tabula falls back to SQLite's internal `_rowid_`) or bulk deletes (`>= 10` rows).
- The exact transactional script wrapped in `BEGIN IMMEDIATE; ... COMMIT;`.
- Press **`p`** (or **`Tab`**) inside the preview modal to toggle between **Inline SQL** (human-readable literals) and **Parameterized SQL** (exact `?` placeholders + bound parameter values).
- Press **`Enter`** / **`y`** to commit atomically, or **`Esc`** / **`n`** to cancel and keep your staged edits intact.

> **Tip:** If you revert a modified cell back to its original value, Tabula automatically removes the `[~]` marker so no redundant `UPDATE` is generated.

---

## 6. Exporting Data

Press **`x`** from any panel (while data is loaded in `[3] Grid`) to open the **Export Data Grid** modal:

1. Press **`Tab`** (or `Up`/`Down`) to cycle formats:
   - **CSV** (RFC-4180 comma-separated values)
   - **TSV** (tab-separated values)
   - **JSON** (formatted array of objects; BLOBs hex-encoded)
   - **SQL** (`BEGIN TRANSACTION; INSERT INTO ...; COMMIT;`)
2. Edit the destination file path (the extension updates automatically when switching formats).
3. Press **`Enter`** to write the file.

Exported rows reflect the currently visible page **including** staged updates and staged inserts while omitting rows marked `[-]` for deletion.

---

## 7. Complete Keybindings Reference

### Global Shortcuts (Normal Mode)
- `1`, `2`, `3`, `4` — Focus Schema / SQL / Grid / Inspector
- `Tab` / `Shift-Tab` — Cycle panels
- `z` — Zoom / unzoom active panel
- `r` — Refresh schema & active table
- `I` — Run `PRAGMA integrity_check`
- `c` — Open Commit Preview modal
- `R` — Rollback all staged changes (with confirmation)
- `u` / `U` — Undo / Redo staged edit
- `x` — Export Data Grid
- `?` — Open in-app Help modal
- `q` — Quit (asks confirmation if uncommitted staged changes exist)

### Panel-Specific Shortcuts
- **Schema `[1]`**: `j`/`k` move · `Enter` load object · `Space`/`h`/`l` fold/unfold · `i` toggle `sqlite_*`
- **SQL `[2]`**: `e`/`i` insert mode · `Esc` normal mode · `F5`/`Ctrl+R` run query · `t`/`w` (`Ctrl+N`/`Ctrl+W` in insert mode) new/close tab · `[`/`]` switch tab · `p`/`n` query history
- **Grid `[3]`**: `h`/`j`/`k`/`l` move cell · `e`/`Enter` edit cell (`Ctrl+N` = `NULL`) · `a` add row · `d` delete/undelete row · `s` sort column · `/` filter `WHERE` · `\` clear filter · `n`/`p` next/prev page
- **Inspector `[4]`**: `h`/`l` or `[`/`]` switch sub-tab · `j`/`k` scroll

---

## 8. Troubleshooting

- **"Terminal too small" message**: Tabula requires at least `60` columns by `18` rows. Enlarge your terminal window (Tabula reacts automatically to `KEY_RESIZE`) or press `q` to quit.
- **Garbled box borders over SSH**: Launch with `--ascii` (and optionally `--monochrome`).
- **"Database is locked/busy"**: Another process is holding a write lock on the SQLite file. Retry after it finishes or launch Tabula with a larger `--timeout` (e.g., `--timeout 15`).
- **"Current grid is read-only"**: Views, custom `SELECT` query results, and databases opened with `--read-only` cannot be edited directly in the staging grid. Select a writable table in `[1] Schema` to stage edits.
