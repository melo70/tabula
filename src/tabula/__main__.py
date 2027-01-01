"""CLI entrypoint for ``python -m tabula``."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from tabula import __version__
from tabula.app import TabulaApp
from tabula.config import AppConfig
from tabula.db.connection import SQLiteConnection, SQLiteError
from tabula.db.repository import SQLiteRepository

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
        help="Open database in strict read-only mode (PRAGMA query_only = ON).",
    )
    parser.add_argument(
        "--ascii",
        action="store_true",
        help="Use ASCII box drawing characters instead of Unicode.",
    )
    parser.add_argument(
        "--monochrome",
        action="store_true",
        help="Disable curses color pairs and use monochrome attributes.",
    )
    parser.add_argument(
        "--page-size",
        type=int,
        default=50,
        help="Number of rows per page in the Data Grid (default: 50).",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=5.0,
        help="SQLite busy/lock timeout in seconds (default: 5.0).",
    )
    parser.add_argument(
        "--show-internal",
        action="store_true",
        help="Include internal sqlite_* catalog objects in the schema tree.",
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

    if args.demo and args.db_path != ":memory:":
        print("Error: --demo can only be used with an in-memory database.", file=sys.stderr)
        return 2

    config = AppConfig(
        db_path=args.db_path,
        read_only=args.read_only,
        ascii_borders=args.ascii,
        monochrome=args.monochrome,
        page_size=max(1, args.page_size),
        busy_timeout_seconds=max(0.1, args.timeout),
        show_internal_tables=args.show_internal,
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
