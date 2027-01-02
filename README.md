<p align="center">
  <img src="https://raw.githubusercontent.com/melo70/tabula/main/docs/assets/tabula-banner.svg" alt="Tabula — Zero-dependency curses SQLite TUI" width="680" />
</p>

# Tabula

**Tabula** is a zero-dependency SQLite terminal browser and safe staging editor built exclusively on Python's standard library (`curses` + `sqlite3`), combining a dense `btop`-inspired panel layout with DBeaver-style staged editing and SQL commit previews.

## Features

- **Zero runtime dependencies**: Pure Python 3.11+ (`curses`, `sqlite3`, standard library only). Ideal for SSH sessions, minimal containers, and servers.
- **btop-inspired dashboard with rounded borders & closed junctions**:
  - Seamless rounded corners (`╭ ╮ ╰ ╯`) and closed shared-border intersections (`┬ ┴ ├ ┤ ┼`) with zero gaps.
  - `[1] Schema`: Collapsible SQLite object tree (Tables, Views, Indexes, Triggers, optional `sqlite_*` internal tables) with row counts.
  - `[2] SQL`: Multi-tab SQL editor supporting **both Standard (Notepad++) mode and optional full Vim modal editing** (`--vim`, `V` toggle, or top-right `V vim`/`V std` pill, saved in `config.json`), with `Ctrl+Space` smart autocomplete, `Ctrl+L` field resolver + `*` expansion, `Ctrl+Enter` / `F5` execution, `Ctrl+D` duplicate line, `Ctrl+K` / `Alt+D` delete line, `Alt+J` join lines, and core Vim motions, counts, operators (`dd`, `yy`, `p`, `cw`, `gcc`, `.`), text objects (`diw`, `ci'`, `di(`), Visual/Visual-Line modes, `/` search, and `:` ex commands.
  - `[3] Grid`: Navigable Data Grid (for tables and SQL query results) with full current-record highlighting (`▸`), Record Viewer (`v`/`Space`), sorting, `WHERE` filtering, and safe in-memory staging (`[+]` INSERT, `[~]` UPDATE, `[-]` DELETE).
  - `[4] Inspector`: PRAGMA metadata tabs for Columns, Indexes, Foreign Keys, Triggers, DDL, plus `PRAGMA integrity_check`.
- **23 Built-In Color Themes + Self-Documenting TOML Config (`config.toml`)**: Press `T` for a live-preview Theme Picker persisted to `~/.config/tabula/config.toml` (backward-compatible with legacy `config.json`). Run `tabula --init-config` (or see [`examples/config.toml`](https://github.com/melo70/tabula/blob/main/examples/config.toml)) to generate a full config file where chosen options are active and all unchosen defaults remain commented out with descriptions.
- **Safe Staging & Commit Preview**:
  - Edits, inserts, and deletes stay in memory until explicitly committed.
  - Reversible staging edits via Command Pattern (`u` Undo / `U` Redo).
  - Commit Preview Modal shows the exact `BEGIN IMMEDIATE; ... COMMIT;` batch (toggleable between inline SQL and parameterized SQL), affected row counts, and warnings (such as tables without explicit `PRIMARY KEY`).
- **Export Strategies**: Export the active Data Grid view to **CSV**, **TSV**, **JSON**, or **SQL INSERT** scripts.
- **Safe Curses Layer**: Strict bounds checking, clipping, monochrome fallback, ASCII border mode (`--ascii`), and graceful degraded view when the terminal is below minimum size (`60x18`).

## Quick Start

Install from PyPI (recommended with `pipx` or `pip`):

```bash
pipx install tabula-tui
# or: pip install tabula-tui

tabula path/to/database.sqlite
```

Or run directly from source (no installation required):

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
  --editor-mode MODE   SQL editor mode: 'standard' (Notepad++) or 'vim' (overrides config)
  --vim                Shortcut for --editor-mode vim
  --config PATH        Custom TOML/JSON config path (default: ~/.config/tabula/config.toml)
  --init-config        Generate a fully documented config.toml (all defaults commented) and exit
  --ascii              Use ASCII box borders instead of btop rounded Unicode borders
  --monochrome         Force monochrome curses attributes
  --page-size N        Rows per page in Data Grid (default: 50)
  --timeout SEC        SQLite busy/lock timeout in seconds (default: 5.0)
  --show-internal      Include internal sqlite_* objects in Schema Tree
  --no-foreign-keys    Disable PRAGMA foreign_keys = ON for this session
  --max-rows N         Maximum rows fetched by execute_sql() (default: 10000)
  --raw-csv            Disable CSV/TSV formula neutralization (CWE-1236) on export
  --demo               Seed an in-memory demo database with sample schema and rows
  --version            Show Tabula version
```

## Keybindings

### Global
| Key | Action |
|---|---|
| `1` / `2` / `3` / `4` | Focus Schema / SQL / Grid / Inspector |
| `Tab` / `Shift-Tab` / `F6` | Cycle panels (`F6` works even inside SQL EDIT / Vim INSERT) |
| `z` | Toggle zoom on active panel |
| `T` | Open Theme Picker (23 themes, live preview, saved to config) |
| `F9` / `Alt+V` | Toggle SQL Editor mode: **NORMAL** (Notepad++, default on first entry) ↔ **VIM** |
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

### SQL Editor `[2]` — NORMAL (Notepad++) & Optional VIM Mode
The first time you enter `[2] SQL`, it always starts in **NORMAL** (Notepad++) mode. Press **`F9`** (or **`Alt+V`**, or click the **`F9 NORMAL` / `F9 VIM`** pill) anytime to switch to **VIM** mode, and press **`F9`** again to return to **NORMAL** mode (you can also launch directly in Vim via `--vim`).

**Leaving `[2] SQL` by keyboard**:
- **Standard mode**: press **`Esc`** (exits `EDIT` → `NAV`, then press `1`/`3`/`4`/`Tab`/`q`), or press **`F6`** / **`Alt+1..4`** directly.
- **Vim mode**: from `INSERT` press **`Esc`** → Vim **`NORMAL`**; from clean `NORMAL` press **`Esc`** again → **`NAV`** (`1`/`3`/`4`/`Tab`/`q`), or leave directly with **`Tab`**, **`F6`**, **`Ctrl+W h/j/k/l`**, or **`Alt+1..4`**.

**Standard Mode (Notepad++ — directly editable on focus):**
- `Esc` / `Alt+1..4`: Exit to panel navigation / jump directly to panels 1–4
- `Ctrl+Enter` / `F5` / `Ctrl+J` / `Ctrl+R`: Execute selected SQL or full buffer
- `Ctrl+Space`: Context-aware smart autocomplete for **Tables, Views & Columns** (`FROM ` -> tables/views, `alias.` -> table columns, general -> fields & tables)
- `Ctrl+L`: Resolve fields of the current table (and expands `*` under cursor into explicit column list; `Ctrl+A` inserts all columns)
- `Shift+Arrows` / `F8` / `Ctrl+A`: Select text / toggle selection anchor / Select All
- `Ctrl+C` / `Ctrl+X` / `Ctrl+V`: Copy / Cut / Paste
- `Ctrl+Z` / `Ctrl+Y`: Editor Undo / Redo
- `Ctrl+D` / `Ctrl+K` (or `Alt+D`) / `Alt+J`: **Duplicate line (or selection)** / **Delete current line** / **Join lines**
- `Alt+Up`/`Down` / `Ctrl+U`/`Alt+U` / `Ctrl+/`: Move line / Lower/Uppercase / Toggle `-- ` comment
- `Ctrl+F` / `F3` / `Ctrl+H` / `Ctrl+G`: Find / Find Next / Find & Replace All / Go to Line
- `Ctrl+S` / `Ctrl+O`: Save / Open `.sql` file
- `Ctrl+N` / `Ctrl+W` / `Alt+Left`/`Right` / `Alt+P`/`N`: New/Close tab, switch tabs, browse query history

**Vim Mode (opt-in modal editing):**
- **Modes**: `i I a A o O s S C` (Insert) · `v` / `V` (Visual / Visual-Line) · `Esc` (Normal)
- **Motions & Counts**: `h j k l`, `w b e W B E`, `0 ^ $`, `gg`, `G`, `<N>G`, `%` (matching parens), `f/F/t/T` + `;`/`,`, counts (`3j`, `5dd`, `2yy`), `Ctrl+D`/`U`/`F`/`B`
- **Operators & Line Ops**: `dd`, `D`, `x`, `X`, `dw`, `cw`, `cc`, `dG`, `dgg`, `yy`/`Y`, `p`/`P` (`yyp` duplicates line!), `r<ch>`, `J`, `>>`/`<<`, `~`, `gcc`, `u` (Undo), `Ctrl+R` (Redo), `.` (dot repeat)
- **Text Objects**: `diw`, `daw`, `ciw`, `ci'`, `ci"`, `ci(`, `di(`, `yiw`
- **Visual Actions**: `d`/`x`, `c`, `y`, `>`/`<`, `u`/`U`/`~`, `gc`, `o`, plus **`Ctrl+Enter`** to execute the visual selection
- **Search & Ex Commands (`:`)**: `/` & `?` search (`n`/`N`/`*`), `:run`, `:w [file]`, `:e <file>`, `:q`, `:qa`, `:tabnew`, `:tabn`, `:tabp`, `:<line>`, `:%s/old/new/g`, `:s/old/new/g`, `:noh`, `:set std`, `:set vim`, `:theme <name>`
- **SQL & Panel Navigation**: `Ctrl+Enter`/`F5` run, `Ctrl+Space` autocomplete, `Ctrl+L` fields, `Tab`/`Shift-Tab`, `Alt+1..4`, `Ctrl+W h/j/k/l/w`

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

## Documentation & Unix/Linux Man Pages

Complete bilingual documentation (with architectural Mermaid diagrams and design pattern walkthroughs) is available in [`docs/`](https://github.com/melo70/tabula/blob/main/docs/README.md):

- **English**: [User Guide](https://github.com/melo70/tabula/blob/main/docs/en/user-guide.md) · [Developer & Architecture Guide](https://github.com/melo70/tabula/blob/main/docs/en/developer-guide.md) · [Man Page `tabula(1)`](https://github.com/melo70/tabula/blob/main/man/man1/tabula.1)
- **Italiano**: [Guida Utente](https://github.com/melo70/tabula/blob/main/docs/it/guida-utente.md) · [Guida allo Sviluppo e all'Architettura](https://github.com/melo70/tabula/blob/main/docs/it/guida-sviluppatore.md) · [Pagina Man `tabula(1)`](https://github.com/melo70/tabula/blob/main/man/it/man1/tabula.1)

View or install the Linux/Unix `man` pages:

```bash
# Preview directly without installing
man ./man/man1/tabula.1          # English
man ./man/it/man1/tabula.1       # Italiano

# Or install for your user (~/.local/share/man) or system-wide (/usr/local/share/man)
./scripts/install-man.sh --user
sudo ./scripts/install-man.sh

# Then read using standard man (auto-selects locale or force with -L)
man tabula
man -L it tabula
```

## Running Tests

```bash
PYTHONPATH=src pytest -v
```

## License

**Tabula** is free software licensed under the **GNU General Public License v3.0 or later (`GPL-3.0-or-later`)**.
See the [`LICENSE`](https://github.com/melo70/tabula/blob/main/LICENSE) file for the full license text.
