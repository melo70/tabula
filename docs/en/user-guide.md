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
7. [Sample Database (`examples/sample_store.sqlite`)](#7-sample-database-examplessample_storesqlite)
8. [Complete Keybindings Reference](#8-complete-keybindings-reference)
9. [Troubleshooting](#9-troubleshooting)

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
| `--theme NAME` | `-t` | `btop_dark` | Selects one of the 23 built-in color themes (overrides saved config). |
| `--list-themes` | — | — | Prints all 23 built-in themes and exits. |
| `--config PATH` | — | `~/.config/tabula/config.json` | Custom path for persistent JSON user preferences. |
| `--ascii` | — | `False` | Uses plain ASCII borders (`+`, `-`, `|`) instead of btop rounded Unicode corners (`╭ ╮ ╰ ╯`). |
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

### `[2]` Multi-Tab SQL Editor (Standard Notepad++ & Optional Vim Mode)

A full-featured multi-tab SQL editor offering **two user-selectable editing modes** persisted automatically in `~/.config/tabula/config.json`:

- **Starts in NORMAL mode + instant `F9` toggle**: the first time you enter `[2] SQL`, it always starts in **NORMAL** (Notepad++) mode. Press **`F9`** (or `Alt+V`, or click the **`F9 NORMAL` / `F9 VIM`** pill on the top-right border) to switch to **VIM**, and press **`F9`** again to return to **NORMAL** (or launch directly in Vim with `--vim`).
- **Leaving `[2] SQL` to other panels via keyboard**:
  - In **Standard (`EDIT`)**: press **`Esc`** to enter `NAV` (then **`1`**, **`3`**, **`4`**, **`Tab`**, **`q`** work immediately), or jump directly with **`F6`** (next panel) or **`Alt+1..4`**.
  - In **Vim**: from `INSERT` press **`Esc`** to return to Vim **`NORMAL`**; from clean `NORMAL` press **`Esc`** again to enter `NAV` (then **`1`**, **`3`**, **`4`**, **`Tab`**, **`q`** work immediately), or leave directly with **`Tab`**, **`F6`**, **`Ctrl+W h/j/k/l`**, or **`Alt+1..4`**.
- **Smart Autocomplete with `Ctrl+Space` (SQL Keywords, Tables, Views & Columns)** *(works in both modes)*:
  - At statement start (`sel`, `upd`, `ins`, `del`, `cre`, or empty buffer): suggests and completes **SQL statement keywords** (`SELECT`, `INSERT INTO`, `UPDATE`, `DELETE FROM`, `WITH`, `CREATE TABLE`, `PRAGMA`, etc.).
  - After `FROM`, `JOIN`, `UPDATE`, `INTO`: suggests all **tables & views** with row counts.
  - After `FROM <table> ` or clause prefixes (`fr`, `wh`, `ord`, `gro`, `hav`, `lim`, `lef`, `ORDER b`): suggests and completes **SQL clauses & functions** (`FROM`, `WHERE`, `ORDER BY`, `GROUP BY`, `HAVING`, `LIMIT`, `LEFT JOIN`, `COUNT(`, etc.).
  - After `table.` or `alias.` (e.g. `c.` or `customers.`): suggests only **columns** of that table with types and `PK`/`NN` tags.
  - Everywhere else (`SELECT`, `WHERE`, `ORDER BY`, etc.): suggests **columns of the active table**, **tables & views**, and **SQL keywords**, filtered live as you type (`Enter` inserts, `Ctrl+A` inserts all columns, `Esc` dismisses).
- **Current-Table Field Resolver with `Ctrl+L` (+ `*` Expansion)** *(works in both modes)*:
  - Resolves fields of the current or SQL-referenced table.
  - **Bonus**: When the cursor is on `*` (e.g. `SELECT *| FROM customers`), `Ctrl+L` expands `*` directly into the full comma-separated column list (`id, full_name, email, ...`)!
- **Executing SQL with `Ctrl+Enter`** (aliases: `F5`, or `:run` in Vim):
  - Enables xterm `modifyOtherKeys` automatically so `Ctrl+Enter` is distinct from `Enter` in modern terminals. Executes the **selected text** (including Vim Visual selections) if active, otherwise the entire buffer.

#### Standard Mode (Notepad++)
Focusing `[2] SQL` immediately activates `EDIT` mode with SQL syntax highlighting, auto-indent, bracket matching on `(` / `)`, `INS`/`OVR` toggle (`Insert`), `Ln X:Y` badge, and clickable action pills (`^D dup`, `^K del`, etc.):
- **Quick Line Ops**: **`Ctrl+D`** (Duplicate current line or selection), **`Ctrl+K`** or **`Alt+D`** (Delete current line), **`Alt+J`** (Join current line with next line), **`Alt+Up`/`Down`** (Move line).
- **Selection & Clipboard**: `Shift+Arrows`, `Shift+Home`/`End`, `F8` (toggle anchor), `Ctrl+A` (Select All), `Ctrl+C` (Copy), `Ctrl+X` (Cut), `Ctrl+V` (Paste).
- **Undo / Redo & Text**: `Ctrl+Z` / `Ctrl+Y`, `Ctrl+U`/`Alt+U` (lowercase/UPPERCASE), `Ctrl+/` (Toggle `-- ` SQL comment), `Tab`/`Shift-Tab` (Indent/Unindent single or multi-line), `Ctrl+Left`/`Right` (Word jump).
- **Find, Replace, Tabs & Files**: `Ctrl+F` (Find), `F3` (Find Next), `Ctrl+H`/`F4` (Find & Replace All), `Ctrl+G` (Go to Line), `Ctrl+S`/`Ctrl+O` (Save/Open `.sql`), `Ctrl+N`/`Ctrl+W` (New/Close tab), `Alt+Left`/`Right` (Switch tabs), `Alt+P`/`Alt+N` (Query history).

#### Vim Mode (Modal Editing)
When enabled, focusing `[2] SQL` enters Vim **`NORMAL`** mode supporting core Vim workflows:

| Category | Supported Commands |
|---|---|
| **Modes** | `i` `I` `a` `A` `o` `O` `s` `S` `C` (Insert) · `v` (Visual) · `V` (Visual Line) · `Esc` (Normal) |
| **Motions** | `h j k l` · `w b e W B E` · `0` `^` `$` · `gg` `G` `<N>G` · `%` (matching parens) · `f/F/t/T` + `;`/`,` |
| **Counts & Scroll** | Count prefixes (`3j`, `5dd`, `2yy`, `10G`) · `Ctrl+D`/`Ctrl+U` (half-page) · `Ctrl+F`/`Ctrl+B` |
| **Editing & Lines** | `dd` (delete line), `D`, `x`, `X`, `dw`, `cw`, `cc`, `dG`, `dgg`, `yy`/`Y`, `p`/`P` (`yyp` duplicates line!), `r<ch>`, `J`, `>>`/`<<`, `~`, `gcc` |
| **Text Objects** | `diw`, `daw`, `ciw`, `yiw`, `ci'`, `ca'`, `ci"`, `di(`, `da(` (word, quotes, parens) |
| **Undo / Redo / Repeat** | `u` (Undo), `Ctrl+R` (Redo), `.` (dot repeat last change) |
| **Visual Mode** | `d`/`x`, `c`, `y`, `>`/`<`, `u`/`U`/`~`, `gc`, `o`, `Ctrl+Enter` (execute visual selection) |
| **Search** | `/pattern`, `?pattern`, `n` (next), `N` (previous), `*` (word under cursor), `:noh` |
| **Ex Commands (`:`)** | `:run`, `:w [file]`, `:e <file>`, `:q`, `:qa`, `:tabnew`, `:tabn`, `:tabp`, `:<line>`, `:%s/old/new/g`, `:s/old/new/g`, `:set std`, `:set vim`, `:theme <name>` |
| **Panels & SQL** | `Tab`/`Shift-Tab`, `Alt+1..4`, `Ctrl+W h/j/k/l/w`, `Ctrl+Space` (autocomplete), `Ctrl+L` (fields), `Ctrl+Enter`/`F5` (run) |

### `[3]` Data Grid (Tables, Query Results & Staging)

Displays both tables and **arbitrary SQL query results** in a navigable grid with **full current-record highlighting**:

- **Current Record Highlight**: The entire active row is highlighted continuously across all columns with a `▸` pointer in the gutter while the active cell stands out further; the header badge displays `Row X/Y`.
- **Keyboard & Mouse Navigation**: `h`/`j`/`k`/`l` or arrows; `0`/`$` (first/last column), `g`/`Home` and `G`/`End` (first/last row), `n`/`p` or `PgDn`/`PgUp` (pages). Full **left-click mouse** (and scroll-wheel) support to focus any card, open tables in Schema, select records/cells in Grid, sort by clicking column headers, trigger border pills (`v info`, `e edit`, `a add`, `d del`, `c commit`, `^↵ run`, etc.), switch SQL/Inspector tabs, and open the Theme Picker from the top bar.
- **Navigable Record Viewer (`v` or `Space`)**: Opens a 2-column vertical-bar modal (`Field │ Value`) with **cursor navigation** across fields (`↑↓`/`j`/`k` or mouse click), horizontal value scrolling (`←→`), quick copy (`y`), and direct field editing (`e`/`Enter` or double-click).
- **Sorting & `WHERE` Filtering**: **`s`** cycles `ASC (▲)` -> `DESC (▼)` -> `OFF`; **`/`** sets a `WHERE` filter; **`\`** clears it.
- **Staging Edits**: **`e`**/`Enter` edits the cell (`Ctrl+N` toggles `NULL`), **`a`** stages `[+]`, **`d`** marks/unmarks `[-]`, **`u`/`U`** Undo/Redo.

### Customizing Graphics: 23 Themes + Persistent Config (`T`)

Press **`T`** (Shift+T) in normal mode (or click `T:<theme>` on the top bar) to open the **Live-Preview Theme Picker**:

- **23 built-in themes**: `btop_dark`, `dracula`, `nord`, `gruvbox`, `monokai`, `tokyo_night`, `catppuccin`, `solarized_dark`, `one_dark`, `matrix`, `cyberpunk`, `amber_crt`, `crimson_ember`, `everforest`, `kanagawa`, `rose_pine`, `ayu_mirage`, `github_dark`, `material_ocean`, `palenight`, `synthwave_84`, `cobalt2`, `horizon_dark`.
- Moving with `Up`/`Down` (`j`/`k`) updates the entire dashboard **live behind the modal**.
- Pressing **`Enter`** applies and **persists** the theme to `~/.config/tabula/config.json` (or `--config` / `$XDG_CONFIG_HOME/tabula/config.json`).
- Pressing **`Esc`** reverts to the previous theme without saving.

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

## 7. Sample Database (`examples/sample_store.sqlite`)

Tabula ships with a ready-to-use fictional retail SQLite database designed so you can immediately explore pagination, `WHERE` filters, safe staging, triggers, views, foreign keys, `WITHOUT ROWID`, and `_rowid_` warnings:

```bash
# Open the sample database in Tabula
PYTHONPATH=src python3 -m tabula examples/sample_store.sqlite

# Or explore safely in read-only mode
PYTHONPATH=src python3 -m tabula examples/sample_store.sqlite --read-only

# Regenerate a clean copy at any time after experimenting
python3 examples/create_sample_db.py
```

### Relational Schema (ER Diagram)

```mermaid
erDiagram
    categories ||--o{ products : "categorizes"
    customers ||--o{ sales : "places"
    payment_types ||--o{ sales : "settles"
    sales ||--o{ sale_items : "contains (ON DELETE CASCADE)"
    products ||--o{ sale_items : "sold in"

    categories {
        INTEGER id PK
        TEXT code UK
        TEXT name UK
        TEXT description
    }
    payment_types {
        INTEGER id PK
        TEXT code UK
        TEXT name UK
        TEXT provider
        REAL fee_pct
        INTEGER is_instant
        INTEGER active
    }
    customers {
        INTEGER id PK
        TEXT full_name
        TEXT email UK
        TEXT city
        TEXT country
        TEXT tier
        INTEGER active
        TEXT created_at
    }
    products {
        INTEGER id PK
        INTEGER category_id FK
        TEXT sku UK
        TEXT name
        REAL unit_price
        INTEGER stock_qty
        INTEGER active
    }
    sales {
        INTEGER id PK
        INTEGER customer_id FK
        INTEGER payment_type_id FK
        TEXT sale_date
        TEXT status
        REAL total_amount
        TEXT notes
    }
    sale_items {
        INTEGER id PK
        INTEGER sale_id FK
        INTEGER product_id FK
        INTEGER quantity
        REAL unit_price
        REAL discount_pct
    }
    app_settings {
        TEXT setting_key PK
        TEXT setting_value
        TEXT updated_at
    }
    audit_log {
        TEXT event_time
        TEXT entity
        TEXT action
        TEXT details
    }
```

### What's Inside the Sample Database

| Object | Type | Rows | What It Demonstrates in Tabula |
|---|---|---|---|
| `categories` | Table | 24 | Proportional product categories (`code` + description) |
| `payment_types` | Table | 10 | Normalized payment methods (`provider`, `fee_pct`, `is_instant`) |
| `customers` | Table | 1000 | International customers with `tier` (`standard`/`silver`/`gold`/`enterprise`) and `CHECK` constraint |
| `products` | Table | 1000 | 1,000 distinct products & variants with unique `sku` and trigger `trg_products_price_audit` |
| `sales` | Table | 400 | Sales linked via FKs to `customers` and `payment_types`, with trigger `trg_sales_status_audit` |
| `sale_items` | Table | ~1029 | Order line items (21 pages: ideal for pagination, filtering, and sorting) |
| `app_settings` | `WITHOUT ROWID` Table | 6 | Demonstrates `WITHOUT ROWID` detection in `[4] Inspector` |
| `audit_log` | Table without PK | 4 | Demonstrates `_rowid_`-based editing and the Commit Preview safety warning |
| `v_sales_summary` | View | 400 | Sales joined with customer, payment type, fee, and line-item totals (read-only) |
| `v_product_revenue` | View | 1000 | Net revenue and units sold across all 1,000 products |
| `v_payment_type_stats` | View | 10 | Order volume and estimated payment fees per payment type |

### Hands-On Walkthroughs to Try

1. **Trigger + Staging Flow**: Open `products`, edit a product's `unit_price` (`e`), press `c` to review the `UPDATE`, confirm (`y`), then inspect `audit_log` to see the automatic `PRICE_CHANGE` row inserted by `trg_products_price_audit`.
2. **Filtering & Sorting**: Open `customers`, press `/` and enter `country = 'Italy' AND tier = 'gold'`, then press `s` on `city` to sort.
3. **Analytical SQL Query in `[2] SQL`**:
   ```sql
   SELECT c.country, COUNT(s.id) AS num_sales, ROUND(SUM(s.total_amount), 2) AS revenue
   FROM sales s
   JOIN customers c ON c.id = s.customer_id
   WHERE s.status != 'cancelled'
   GROUP BY c.country
   ORDER BY revenue DESC;
   ```
4. **Testing `_rowid_` Warnings**: Stage an edit in `audit_log` and press `c` to observe Tabula's automatic warning for tables lacking an explicit `PRIMARY KEY`.

---

## 8. Complete Keybindings Reference

### Global Shortcuts (Normal Mode)
- `1`, `2`, `3`, `4` — Focus Schema / SQL / Grid / Inspector
- `Tab` / `Shift-Tab` — Cycle panels
- `z` — Zoom / unzoom active panel
- `T` — Open live-preview Theme Picker (23 themes, saved to `config.json`)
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
- **SQL `[2]`**: `e`/`i` insert mode · `Esc` normal · `Ctrl+Enter`/`F5` run query · `Ctrl+L` field autocomplete · `Ctrl+C`/`X`/`V` clipboard · `Ctrl+Z`/`Y` undo/redo · `Ctrl+D` dup line · `Ctrl+K` del line · `Alt+Up`/`Down` move line · `Ctrl+/` comment · `Ctrl+F`/`F3`/`Ctrl+H`/`Ctrl+G` find/replace/goto · `Ctrl+S`/`O` save/open `.sql` · `t`/`w` (`Ctrl+N`/`W`) tab · `[`/`]` switch · `p`/`n` history
- **Grid `[3]`**: `h`/`j`/`k`/`l` navigate (current record highlighted with `▸`) · `0`/`$` first/last col · `v`/`Space` Record Viewer · `e`/`Enter` edit cell (`Ctrl+N` = `NULL`) · `a` add row · `d` delete/undelete · `s` sort · `/` filter `WHERE` · `\` clear filter · `n`/`p` next/prev page
- **Inspector `[4]`**: `h`/`l` or `[`/`]` switch sub-tab · `j`/`k` scroll

---

## 9. Troubleshooting

- **"Terminal too small" message**: Tabula requires at least `60` columns by `18` rows. Enlarge your terminal window (Tabula reacts automatically to `KEY_RESIZE`) or press `q` to quit.
- **Garbled box borders over SSH**: Launch with `--ascii` (and optionally `--monochrome`).
- **"Database is locked/busy"**: Another process is holding a write lock on the SQLite file. Retry after it finishes or launch Tabula with a larger `--timeout` (e.g., `--timeout 15`).
- **"Current grid is read-only"**: Views, custom `SELECT` query results, and databases opened with `--read-only` cannot be edited directly in the staging grid. Select a writable table in `[1] Schema` to stage edits.
