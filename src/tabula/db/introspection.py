"""SQLite schema introspection: tables, views, indexes, triggers, FKs, and DDL."""

from __future__ import annotations

from dataclasses import dataclass, field

from tabula.db.connection import SQLiteConnection, SQLiteError, quote_ident


@dataclass(frozen=True)
class ColumnInfo:
    """Column metadata from PRAGMA table_info."""

    cid: int
    name: str
    col_type: str
    notnull: bool
    default_value: str | None
    pk_index: int  # 0 if not PK, 1..N for composite PK order

    @property
    def is_pk(self) -> bool:
        return self.pk_index > 0


@dataclass(frozen=True)
class ForeignKeyInfo:
    """Foreign key constraint metadata from PRAGMA foreign_key_list."""

    fk_id: int
    seq: int
    ref_table: str
    from_col: str
    to_col: str
    on_update: str
    on_delete: str
    match: str


@dataclass(frozen=True)
class IndexInfo:
    """Index metadata combining PRAGMA index_list, index_info, and DDL."""

    name: str
    unique: bool
    origin: str  # 'c' = CREATE INDEX, 'u' = UNIQUE, 'pk' = PRIMARY KEY
    partial: bool
    columns: tuple[str, ...] = ()
    ddl: str = ""


@dataclass(frozen=True)
class TriggerInfo:
    """Trigger metadata from sqlite_master."""

    name: str
    table_name: str
    ddl: str


@dataclass(frozen=True)
class SchemaObject:
    """Top-level schema object node for the browser tree."""

    name: str
    obj_type: str  # table | view | index | trigger
    table_name: str
    ddl: str
    row_count: int | None = None


@dataclass(frozen=True)
class TableDetails:
    """Detailed metadata for a table or view."""

    name: str
    obj_type: str  # table | view
    ddl: str
    columns: tuple[ColumnInfo, ...] = ()
    foreign_keys: tuple[ForeignKeyInfo, ...] = ()
    indexes: tuple[IndexInfo, ...] = ()
    triggers: tuple[TriggerInfo, ...] = ()
    row_count: int | None = None
    has_rowid: bool = True

    @property
    def primary_key_columns(self) -> tuple[str, ...]:
        pks = sorted((c for c in self.columns if c.is_pk), key=lambda c: c.pk_index)
        return tuple(c.name for c in pks)

    @property
    def is_editable(self) -> bool:
        if self.obj_type != "table":
            return False
        return bool(self.primary_key_columns) or self.has_rowid


@dataclass(frozen=True)
class SchemaTree:
    """Full categorized SQLite schema tree."""

    tables: tuple[SchemaObject, ...] = field(default_factory=tuple)
    views: tuple[SchemaObject, ...] = field(default_factory=tuple)
    indexes: tuple[SchemaObject, ...] = field(default_factory=tuple)
    triggers: tuple[SchemaObject, ...] = field(default_factory=tuple)

    @property
    def total_objects(self) -> int:
        return len(self.tables) + len(self.views) + len(self.indexes) + len(self.triggers)

    def find_object(self, name: str, obj_type: str | None = None) -> SchemaObject | None:
        buckets: tuple[tuple[SchemaObject, ...], ...]
        if obj_type == "table":
            buckets = (self.tables,)
        elif obj_type == "view":
            buckets = (self.views,)
        elif obj_type == "index":
            buckets = (self.indexes,)
        elif obj_type == "trigger":
            buckets = (self.triggers,)
        else:
            buckets = (self.tables, self.views, self.indexes, self.triggers)
        for bucket in buckets:
            for item in bucket:
                if item.name == name:
                    return item
        return None


class SchemaIntrospector:
    """Reads SQLite catalog tables and PRAGMAs to produce typed metadata."""

    def __init__(self, conn: SQLiteConnection) -> None:
        self._conn = conn

    def load_schema_tree(self, *, include_internal: bool = False) -> SchemaTree:
        """Load tables, views, indexes, and triggers from sqlite_master."""
        where = "" if include_internal else "WHERE name NOT LIKE 'sqlite_%'"
        rows = self._conn.fetchall(
            f"SELECT type, name, tbl_name, sql FROM sqlite_master {where} "
            "ORDER BY type, lower(name)"
        )
        tables: list[SchemaObject] = []
        views: list[SchemaObject] = []
        indexes: list[SchemaObject] = []
        triggers: list[SchemaObject] = []

        for row in rows:
            obj_type = str(row["type"])
            name = str(row["name"])
            tbl_name = str(row["tbl_name"])
            ddl = str(row["sql"] or "")
            count: int | None = None
            # Only count physical tables eagerly; avoid running untrusted/recursive views on open
            if obj_type == "table":
                count = self.count_rows(name)
            obj = SchemaObject(
                name=name,
                obj_type=obj_type,
                table_name=tbl_name,
                ddl=ddl,
                row_count=count,
            )
            if obj_type == "table":
                tables.append(obj)
            elif obj_type == "view":
                views.append(obj)
            elif obj_type == "index":
                indexes.append(obj)
            elif obj_type == "trigger":
                triggers.append(obj)

        return SchemaTree(
            tables=tuple(tables),
            views=tuple(views),
            indexes=tuple(indexes),
            triggers=tuple(triggers),
        )

    def count_rows(self, table_or_view: str) -> int | None:
        """Return exact row count for a table/view, or None if unreadable/timed out."""
        try:
            with self._conn.query_step_limit(500_000):
                row = self._conn.fetchone(f"SELECT COUNT(*) FROM {quote_ident(table_or_view)}")
            return int(row[0]) if row is not None else 0
        except SQLiteError:
            return None

    def table_has_rowid(self, table_name: str) -> bool:
        """Return True if the table supports SQLite's hidden ``_rowid_`` column."""
        try:
            cur = self._conn.execute(f"SELECT _rowid_ FROM {quote_ident(table_name)} LIMIT 0")
            cur.close()
            return True
        except SQLiteError:
            return False

    def get_table_details(self, name: str) -> TableDetails:
        """Load complete PRAGMA details, indexes, FKs, triggers, and DDL for a table or view."""
        master_row = self._conn.fetchone(
            "SELECT type, sql FROM sqlite_master WHERE name = ? AND type IN ('table', 'view')",
            (name,),
        )
        obj_type = str(master_row["type"]) if master_row else "table"
        ddl = str(master_row["sql"] or "") if master_row else ""

        col_rows = self._conn.pragma_table_info(name)
        columns = tuple(
            ColumnInfo(
                cid=int(r["cid"]),
                name=str(r["name"]),
                col_type=str(r["type"] or ""),
                notnull=bool(r["notnull"]),
                default_value=None if r["dflt_value"] is None else str(r["dflt_value"]),
                pk_index=int(r["pk"]),
            )
            for r in col_rows
        )

        fk_rows = self._conn.pragma_foreign_key_list(name)
        foreign_keys = tuple(
            ForeignKeyInfo(
                fk_id=int(r["id"]),
                seq=int(r["seq"]),
                ref_table=str(r["table"]),
                from_col=str(r["from"]),
                to_col=str(r["to"] or ""),
                on_update=str(r["on_update"]),
                on_delete=str(r["on_delete"]),
                match=str(r["match"]),
            )
            for r in fk_rows
        )

        idx_ddls: dict[str, str] = {}
        for row in self._conn.fetchall(
            "SELECT name, sql FROM sqlite_master WHERE type = 'index' AND tbl_name = ?",
            (name,),
        ):
            idx_ddls[str(row["name"])] = str(row["sql"] or "")

        indexes: list[IndexInfo] = []
        for idx_row in self._conn.pragma_index_list(name):
            idx_name = str(idx_row["name"])
            info_rows = self._conn.pragma_index_info(idx_name)
            idx_cols = tuple(
                str(ir["name"] or f"expr#{ir['seqno']}")
                for ir in sorted(info_rows, key=lambda r: int(r["seqno"]))
            )
            indexes.append(
                IndexInfo(
                    name=idx_name,
                    unique=bool(idx_row["unique"]),
                    origin=str(idx_row["origin"]),
                    partial=bool(idx_row["partial"]),
                    columns=idx_cols,
                    ddl=idx_ddls.get(idx_name, ""),
                )
            )

        trig_rows = self._conn.fetchall(
            "SELECT name, tbl_name, sql FROM sqlite_master "
            "WHERE type = 'trigger' AND tbl_name = ? ORDER BY lower(name)",
            (name,),
        )
        triggers = tuple(
            TriggerInfo(
                name=str(r["name"]),
                table_name=str(r["tbl_name"]),
                ddl=str(r["sql"] or ""),
            )
            for r in trig_rows
        )

        has_rowid = self.table_has_rowid(name) if obj_type == "table" else False
        row_count = self.count_rows(name)

        return TableDetails(
            name=name,
            obj_type=obj_type,
            ddl=ddl,
            columns=columns,
            foreign_keys=foreign_keys,
            indexes=tuple(indexes),
            triggers=triggers,
            row_count=row_count,
            has_rowid=has_rowid,
        )

    def get_object_ddl(self, name: str) -> str:
        """Return raw DDL statement for any named schema object."""
        row = self._conn.fetchone(
            "SELECT sql FROM sqlite_master WHERE name = ?",
            (name,),
        )
        return str(row["sql"] or "") if row else ""

    def run_integrity_check(self) -> list[str]:
        """Run PRAGMA integrity_check and return its lines."""
        return self._conn.pragma_integrity_check()
