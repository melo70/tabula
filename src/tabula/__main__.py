"""CLI entrypoint for ``python -m tabula``."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from tabula import __version__
from tabula.app import TabulaApp
from tabula.config import AppConfig, ConfigStore
from tabula.db.connection import SQLiteConnection, SQLiteError
from tabula.db.repository import SQLiteRepository
from tabula.ui.theme import THEMES, list_themes

_DEMO_SCHEMA_SQL = (
    "PRAGMA foreign_keys = ON;",
    """
    CREATE TABLE users (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        username TEXT NOT NULL UNIQUE,
        email TEXT NOT NULL,
        role TEXT NOT NULL DEFAULT 'member',
        active INTEGER NOT NULL DEFAULT 1
    );
    """,
    """
    CREATE TABLE projects (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        owner_id INTEGER NOT NULL,
        name TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'active',
        FOREIGN KEY (owner_id) REFERENCES users(id) ON DELETE CASCADE
    );
    """,
    """
    CREATE TABLE tasks (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        project_id INTEGER NOT NULL,
        title TEXT NOT NULL,
        priority INTEGER NOT NULL DEFAULT 2,
        done INTEGER NOT NULL DEFAULT 0,
        FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
    );
    """,
    "CREATE INDEX idx_tasks_project_done ON tasks(project_id, done);",
    """
    CREATE VIEW open_tasks_view AS
    SELECT t.id, p.name AS project, u.username AS owner, t.title, t.priority
    FROM tasks t
    JOIN projects p ON p.id = t.project_id
    JOIN users u ON u.id = p.owner_id
    WHERE t.done = 0;
    """,
    """
    CREATE TRIGGER trg_users_lowercase_role
    AFTER INSERT ON users
    BEGIN
        UPDATE users SET role = lower(NEW.role) WHERE id = NEW.id;
    END;
    """,
    "INSERT INTO users (username, email, role) VALUES ('ada', 'ada@tabula.dev', 'admin');",
    "INSERT INTO users (username, email, role) VALUES ('linus', 'linus@tabula.dev', 'maintainer');",
    "INSERT INTO users (username, email, role) VALUES ('grace', 'grace@tabula.dev', 'engineer');",
    "INSERT INTO projects (owner_id, name, status) VALUES (1, 'Tabula TUI', 'active');",
    "INSERT INTO projects (owner_id, name, status) VALUES (2, 'SQLite Toolkit', 'planning');",
    "INSERT INTO tasks (project_id, title, priority, done) VALUES (1, 'Safe curses renderer', 1, 1);",
    "INSERT INTO tasks (project_id, title, priority, done) VALUES (1, 'Staging commit preview', 1, 0);",
    "INSERT INTO tasks (project_id, title, priority, done) VALUES (2, 'Benchmark PRAGMA queries', 2, 0);",
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tabula",
        description="Tabula — zero-dependency curses SQLite browser and safe staging editor.",
    )
    parser.add_argument(
        "db_path",
        nargs="?",
        default=":memory:",
        help="Path to SQLite database file, URI, or ':memory:' (default: :memory:).",
    )
    parser.add_argument(
        "-r",
        "--read-only",
        action="store_true",
        default=None,
        help="Open database in strict read-only mode (authorizer + mode=ro + query_only).",
    )
    parser.add_argument(
        "-t",
        "--theme",
        default=None,
        choices=sorted(THEMES.keys()),
        help="Color theme key (overrides saved config; press 'T' in-app for live picker).",
    )
    parser.add_argument(
        "--editor-mode",
        default=None,
        choices=("standard", "vim"),
        help="SQL editor keybinding mode: 'standard' (NORMAL/Notepad++) or 'vim'.",
    )
    parser.add_argument(
        "--vim",
        action="store_true",
        help="Shorthand for --editor-mode vim.",
    )
    parser.add_argument(
        "--list-themes",
        action="store_true",
        help="List all built-in themes and exit.",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Custom path to persistent TOML/JSON config file (default: ~/.config/tabula/config.toml).",
    )
    parser.add_argument(
        "--init-config",
        action="store_true",
        help="Create a fully documented config.toml with all options commented out and exit.",
    )
    parser.add_argument(
        "--ascii",
        action="store_true",
        default=None,
        help="Use ASCII box drawing characters instead of btop rounded Unicode borders.",
    )
    parser.add_argument(
        "--monochrome",
        action="store_true",
        default=None,
        help="Disable curses color pairs and use monochrome attributes.",
    )
    parser.add_argument(
        "--page-size",
        type=int,
        default=None,
        help="Number of rows per page in the Data Grid (default: 50 or config value).",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=None,
        help="SQLite busy/lock timeout in seconds (default: 5.0 or config value).",
    )
    parser.add_argument(
        "--show-internal",
        action="store_true",
        default=None,
        help="Include internal sqlite_* catalog objects in the schema tree.",
    )
    parser.add_argument(
        "--no-foreign-keys",
        action="store_true",
        default=None,
        help="Disable PRAGMA foreign_keys = ON for this session.",
    )
    parser.add_argument(
        "--max-rows",
        type=int,
        default=None,
        help="Maximum rows fetched by execute_sql() (default: 10000 or config value).",
    )
    parser.add_argument(
        "--raw-csv",
        action="store_true",
        default=None,
        help="Disable CSV/TSV spreadsheet formula neutralization (CWE-1236) on export.",
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Populate an in-memory demo database with sample tables, views, indexes, and triggers.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
    )
    return parser


def seed_demo_database(conn: SQLiteConnection) -> None:
    """Populate a fresh database with sample schema and data for exploration."""
    for stmt in _DEMO_SCHEMA_SQL:
        conn.execute(stmt)


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.list_themes:
        for pal in list_themes():
            print(f"{pal.key:<16} {pal.name:<18} — {pal.description}")
        return 0

    store = ConfigStore(args.config)

    if args.init_config:
        created = store.init_template(overwrite=False)
        if created:
            print(f"Created Tabula configuration file: {store.path}")
        else:
            print(f"Configuration file already exists (not overwritten): {store.path}")
        return 0

    if args.demo and args.db_path != ":memory:":
        print("Error: --demo can only be used with an in-memory database.", file=sys.stderr)
        return 2

    prefs, explicit_keys = store.load_with_explicit()

    if args.vim:
        chosen_editor_mode = "vim"
    elif args.editor_mode is not None:
        chosen_editor_mode = args.editor_mode
    elif "editor_mode" in explicit_keys:
        chosen_editor_mode = prefs.editor_mode
    else:
        chosen_editor_mode = "standard"

    config = AppConfig(
        db_path=args.db_path,
        read_only=True if args.read_only else prefs.read_only,
        theme=args.theme if args.theme is not None else prefs.theme,
        editor_mode=chosen_editor_mode,
        ascii_borders=args.ascii if args.ascii is not None else prefs.ascii_borders,
        monochrome=args.monochrome if args.monochrome is not None else prefs.monochrome,
        page_size=max(1, args.page_size if args.page_size is not None else prefs.page_size),
        busy_timeout_seconds=max(
            0.1,
            args.timeout if args.timeout is not None else prefs.busy_timeout_seconds,
        ),
        foreign_keys=False if args.no_foreign_keys else prefs.foreign_keys,
        trusted_schema=prefs.trusted_schema,
        max_query_rows=max(
            100,
            args.max_rows if args.max_rows is not None else prefs.max_query_rows,
        ),
        max_undo_depth=prefs.max_undo_depth,
        max_query_history=prefs.max_query_history,
        max_sql_file_mb=prefs.max_sql_file_mb,
        show_internal_tables=(
            args.show_internal if args.show_internal is not None else prefs.show_internal_tables
        ),
        sanitize_csv_formulas=False if args.raw_csv else prefs.sanitize_csv_formulas,
        max_col_width=prefs.max_col_width,
        min_col_width=prefs.min_col_width,
        config_path=args.config,
        layout=prefs.to_layout_limits(),
    )

    try:
        if args.demo:
            conn = SQLiteConnection(":memory:", read_only=False, timeout=config.busy_timeout_seconds)
            seed_demo_database(conn)
            if config.read_only:
                conn.execute("PRAGMA query_only = ON")
            repo = SQLiteRepository(conn)
            app = TabulaApp(config, repository=repo)
        else:
            app = TabulaApp(config)
    except SQLiteError as exc:
        print(f"Failed to open SQLite database '{config.db_path}': {exc}", file=sys.stderr)
        return 1

    app.run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
