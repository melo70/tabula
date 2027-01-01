# Tabula

**Tabula** is a zero-dependency SQLite terminal browser and safe staging editor built exclusively on Python's standard library (`curses` + `sqlite3`), combining a dense `btop`-inspired panel layout with DBeaver-style staged editing and SQL commit previews.

## Features

- **Zero runtime dependencies**: Pure Python 3.11+ (`curses`, `sqlite3`, standard library only). Ideal for SSH sessions, minimal containers, and servers.
- **btop-inspired dashboard with rounded borders & closed junctions**:
  - Seamless rounded corners (`╭ ╮ ╰ ╯`) and closed shared-border intersections (`┬ ┴ ├ ┤ ┼`) with zero gaps.
  - `[1] Schema`: Collapsible SQLite object tree (Tables, Views, Indexes, Triggers, optional `sqlite_*` internal tables) with row counts.
  - `[2] SQL`: Notepad++-inspired multi-tab SQL editor with `Ctrl+L` current-table field autocomplete, `Ctrl+Enter` / `F5` query execution (selection or buffer), `Shift+Arrows` selection, `Ctrl+C`/`X`/`V` clipboard, `Ctrl+Z`/`Y` undo/redo, `Ctrl+D` duplicate line, `Ctrl+K` delete line, `Alt+Up`/`Down` move line, `Ctrl+/` comment toggle, `Ctrl+F`/`H`/`G` find/replace/goto, `Ctrl+S`/`O` save/open `.sql`, bracket matching, and auto-indent.
  - `[3] Grid`: Navigable Data Grid (for tables and SQL query results) with full current-record highlighting (`▸`), Record Viewer (`v`/`Space`), sorting, `WHERE` filtering, and safe in-memory staging (`[+]` INSERT, `[~]` UPDATE, `[-]` DELETE).
  - `[4] Inspector`: PRAGMA metadata tabs for Columns, Indexes, Foreign Keys, Triggers, DDL, plus `PRAGMA integrity_check`.
- **23 Built-In Color Themes + Persistent Config**: Press `T` for a live-preview Theme Picker (`btop_dark`, `dracula`, `nord`, `gruvbox`, `monokai`, `tokyo_night`, `catppuccin`, `solarized_dark`, `one_dark`, `matrix`, `cyberpunk`, `amber_crt`, `crimson_ember`, `everforest`, `kanagawa`, `rose_pine`, `ayu_mirage`, `github_dark`, `material_ocean`, `palenight`, `synthwave_84`, `cobalt2`, `horizon_dark`) persisted automatically to `~/.config/tabula/config.json`.
- **Safe Staging & Commit Preview**:
  - Edits, inserts, and deletes stay in memory until explicitly committed.
  - Reversible staging edits via Command Pattern (`u` Undo / `U` Redo).
  - Commit Preview Modal shows the exact `BEGIN IMMEDIATE; ... COMMIT;` batch (toggleable between inline SQL and parameterized SQL), affected row counts, and warnings (such as tables without explicit `PRIMARY KEY`).
- **Export Strategies**: Export the active Data Grid view to **CSV**, **TSV**, **JSON**, or **SQL INSERT** scripts.
- **Safe Curses Layer**: Strict bounds checking, clipping, monochrome fallback, ASCII border mode (`--ascii`), and graceful degraded view when the terminal is below minimum size (`60x18`).

## Quick Start

Run directly from source (no installation required):

```bash
PYTHONPATH=src python3 -m tabula path/to/database.sqlite
```

Or open the ready-to-use sample retail database (24 `categories`, 1,000 `products`, 1,000 `customers`, 10 `payment_types`, 400 `sales`, 1,000+ `sale_items`, 3 views, triggers, and `WITHOUT ROWID` / `_rowid_` tables):

```bash
PYTHONPATH=src python3 -m tabula examples/sample_store.sqlite

# Regenerate a clean copy at any time
python3 examples/create_sample_db.py
```

Or try the built-in in-memory demo database:

```bash
PYTHONPATH=src python3 -m tabula --demo
```

Or install in editable mode:

```bash
pip install -e .
tabula path/to/database.sqlite
```

### CLI Options

```text
python3 -m tabula [db_path] [options]

  db_path              Path to SQLite DB file, URI, or ':memory:' (default: :memory:)
  -r, --read-only      Open in strict read-only mode (PRAGMA query_only = ON)
  -t, --theme NAME     Select color theme (overrides saved config)
  --list-themes        List all 23 built-in color themes and exit
  --config PATH        Custom JSON config path (default: ~/.config/tabula/config.json)
  --ascii              Use ASCII box borders instead of btop rounded Unicode borders
  --monochrome         Force monochrome curses attributes
  --page-size N        Rows per page in Data Grid (default: 50)
  --timeout SEC        SQLite busy/lock timeout in seconds (default: 5.0)
  --show-internal      Include internal sqlite_* objects in Schema Tree
  --demo               Seed an in-memory demo database with sample schema and rows
  --version            Show Tabula version
```

## Keybindings

### Global
| Key | Action |
|---|---|
| `1` / `2` / `3` / `4` | Focus Schema / SQL / Grid / Inspector |
| `Tab` / `Shift-Tab` | Cycle panels |
| `z` | Toggle zoom on active panel |
| `T` | Open Theme Picker (23 themes, live preview, saved to config) |
| `r` | Refresh schema & active table |
| `I` | Run `PRAGMA integrity_check` |
| `c` | Open Commit Preview modal |
| `R` | Rollback staged changes |
| `u` / `U` | Undo / Redo staged edit |
| `x` | Export visible grid (`CSV`, `TSV`, `JSON`, `SQL`) |
| `?` | Show keybindings help |
| `q` | Quit (asks confirmation if staged changes exist) |

### Schema Tree `[1]`
- `j`/`k` or `Up`/`Down`: Navigate tree
- `Enter`: Load table/view into Grid & Inspector (or inspect index/trigger DDL)
- `Space` / `h` / `l`: Collapse/expand category
- `i`: Toggle internal `sqlite_*` tables

### SQL Editor `[2]` (Notepad++ Features — directly editable on focus)
- `Esc` / `Alt+1..4`: Exit to panel navigation / jump directly to panels 1–4
- `Ctrl+Enter` / `F5` / `Ctrl+J` / `Ctrl+R`: Execute selected SQL or full buffer
- `Ctrl+Space`: Context-aware smart autocomplete for **Tables, Views & Columns** (`FROM ` -> tables/views, `alias.` -> table columns, general -> fields & tables)
- `Ctrl+L`: Resolve fields of the current table (and expands `*` under cursor into explicit column list; `Ctrl+A` inserts all columns)
- `Shift+Arrows` / `F8` / `Ctrl+A`: Select text / toggle selection anchor / Select All
- `Ctrl+C` / `Ctrl+X` / `Ctrl+V`: Copy / Cut / Paste
- `Ctrl+Z` / `Ctrl+Y`: Editor Undo / Redo
- `Ctrl+D` / `Ctrl+K` / `Alt+Up`/`Down` / `Ctrl+U`/`Alt+U` / `Ctrl+/`: Duplicate / Delete / Move line / Lower/Uppercase / Toggle `-- ` comment
- `Ctrl+F` / `F3` / `Ctrl+H` / `Ctrl+G`: Find / Find Next / Find & Replace All / Go to Line
- `Ctrl+S` / `Ctrl+O`: Save / Open `.sql` file
- `Ctrl+N` / `Ctrl+W` / `Alt+Left`/`Right` / `Alt+P`/`N`: New/Close tab, switch tabs, browse query history

### Data Grid `[3]`
- `h`/`j`/`k`/`l` or Arrows: Navigate records & cells (entire current record highlighted with `▸`)
- `0` / `$` and `g` / `G`: Jump to first/last column and first/last row
- `v` / `Space`: Open navigable 2-column Record Viewer (`Field │ Value` with cursor, `y` copy, `e`/`Enter` edit)
- **Mouse Support**: Left-click any card, Schema item, Grid record/cell, column header (sort), border action pill (`c commit`, `v info`, `^↵ run`, etc.), SQL/Inspector tab, modal item, or top-bar theme badge; scroll wheel supported everywhere.
- `e` / `Enter`: Edit selected cell (`Ctrl+N` toggles `NULL`) or view record on read-only query results
- `a`: Stage a new `INSERT` row
- `d`: Mark / unmark selected row for `DELETE` (or remove staged insert)
- `s`: Cycle sort (`ASC` -> `DESC` -> `OFF`) on active column
- `/` and `\`: Set `WHERE` filter / Clear filter
- `n` / `p` (or `PgDn` / `PgUp`): Next / Previous page

### Inspector `[4]`
- `h`/`l` or `[`/`]`: Switch between `Columns`, `Indexes`, `Foreign Keys`, `Triggers`, and `DDL`
- `j`/`k`: Scroll content

## Documentation

Complete bilingual documentation (with architectural Mermaid diagrams and design pattern walkthroughs) is available in [`docs/`](docs/README.md):

- **English**: [User Guide](docs/en/user-guide.md) · [Developer & Architecture Guide](docs/en/developer-guide.md)
- **Italiano**: [Guida Utente](docs/it/guida-utente.md) · [Guida allo Sviluppo e all'Architettura](docs/it/guida-sviluppatore.md)

## Running Tests

```bash
PYTHONPATH=src pytest -v
```
