# Tabula

**Tabula** is a zero-dependency SQLite terminal browser and safe staging editor built exclusively on Python's standard library (`curses` + `sqlite3`), combining a dense `btop`-inspired panel layout with DBeaver-style staged editing and SQL commit previews.

## Features

- **Zero runtime dependencies**: Pure Python 3.11+ (`curses`, `sqlite3`, standard library only). Ideal for SSH sessions, minimal containers, and servers.
- **Dashboard layout with zoom & resilient resize**:
  - `[1] Schema`: Collapsible SQLite object tree (Tables, Views, Indexes, Triggers, optional `sqlite_*` internal tables) with row counts.
  - `[2] SQL`: Multi-tab SQL editor with session query history, keyword highlighting, and automatic schema refresh after DDL (`CREATE` / `ALTER` / `DROP`).
  - `[3] Grid`: Paginated Data Grid with column sorting, `WHERE` filtering, and safe in-memory staging (`[+]` INSERT, `[~]` UPDATE, `[-]` DELETE).
  - `[4] Inspector`: PRAGMA metadata tabs for Columns, Indexes, Foreign Keys, Triggers, DDL, plus `PRAGMA integrity_check`.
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

Or open the ready-to-use sample retail database (`customers`, `categories`, `products`, `sales`, `sale_items`, views, triggers, and `WITHOUT ROWID` / `_rowid_` tables):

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
  --ascii              Use ASCII box borders instead of Unicode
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

### SQL Editor `[2]`
- `e` / `i`: Enter `INSERT` editing mode (`Esc` returns to `NORMAL`)
- `F5` / `Ctrl+R`: Execute SQL statement
- `t` / `w` (or `Ctrl+N` / `Ctrl+W` in edit mode): New tab / Close tab
- `[` / `]`: Switch SQL tabs
- `p` / `n`: Browse session query history (`NORMAL` mode)

### Data Grid `[3]`
- `h`/`j`/`k`/`l` or Arrows: Move cell cursor
- `e` / `Enter`: Edit selected cell (`Ctrl+N` toggles `NULL`)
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
