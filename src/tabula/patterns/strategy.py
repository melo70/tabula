"""Strategy pattern for data export (CSV, TSV, JSON, SQL INSERT) and DML previews."""

from __future__ import annotations

import csv
import io
import json
import re
from abc import ABC, abstractmethod
from collections.abc import Sequence
from typing import Any

from tabula.core.transactions import SqlStatement
from tabula.db.connection import format_sql_literal, quote_ident


class ExportStrategy(ABC):
    """Abstract strategy for serializing tabular query results."""

    @property
    @abstractmethod
    def format_name(self) -> str:
        """Short uppercase name of the format (e.g. 'CSV')."""

    @property
    @abstractmethod
    def file_extension(self) -> str:
        """Default file extension including leading dot (e.g. '.csv')."""

    @abstractmethod
    def export(
        self,
        columns: Sequence[str],
        rows: Sequence[Sequence[Any]],
        *,
        table_name: str | None = None,
    ) -> str:
        """Serialize columns and rows to a formatted text payload."""


class CsvExportStrategy(ExportStrategy):
    """RFC-4180 CSV export strategy with CWE-1236 spreadsheet formula neutralization."""

    def __init__(self, *, sanitize_formulas: bool = True) -> None:
        self._sanitize_formulas = sanitize_formulas

    @property
    def format_name(self) -> str:
        return "CSV"

    @property
    def file_extension(self) -> str:
        return ".csv"

    def export(
        self,
        columns: Sequence[str],
        rows: Sequence[Sequence[Any]],
        *,
        table_name: str | None = None,
    ) -> str:
        buf = io.StringIO()
        writer = csv.writer(buf, lineterminator="\n")
        writer.writerow(
            [_sanitize_spreadsheet_cell(c) if self._sanitize_formulas else str(c) for c in columns]
        )
        for row in rows:
            writer.writerow(
                [
                    ""
                    if v is None
                    else (
                        _sanitize_spreadsheet_cell(_stringify_cell(v))
                        if self._sanitize_formulas
                        else _stringify_cell(v)
                    )
                    for v in row
                ]
            )
        return buf.getvalue()


class TsvExportStrategy(ExportStrategy):
    """Tab-separated values export strategy with CWE-1236 formula neutralization."""

    def __init__(self, *, sanitize_formulas: bool = True) -> None:
        self._sanitize_formulas = sanitize_formulas

    @property
    def format_name(self) -> str:
        return "TSV"

    @property
    def file_extension(self) -> str:
        return ".tsv"

    def export(
        self,
        columns: Sequence[str],
        rows: Sequence[Sequence[Any]],
        *,
        table_name: str | None = None,
    ) -> str:
        buf = io.StringIO()
        writer = csv.writer(buf, delimiter="\t", lineterminator="\n")
        writer.writerow(
            [_sanitize_spreadsheet_cell(c) if self._sanitize_formulas else str(c) for c in columns]
        )
        for row in rows:
            writer.writerow(
                [
                    ""
                    if v is None
                    else (
                        _sanitize_spreadsheet_cell(_stringify_cell(v))
                        if self._sanitize_formulas
                        else _stringify_cell(v)
                    )
                    for v in row
                ]
            )
        return buf.getvalue()


class JsonExportStrategy(ExportStrategy):
    """Pretty-printed JSON array-of-objects export strategy."""

    @property
    def format_name(self) -> str:
        return "JSON"

    @property
    def file_extension(self) -> str:
        return ".json"

    def export(
        self,
        columns: Sequence[str],
        rows: Sequence[Sequence[Any]],
        *,
        table_name: str | None = None,
    ) -> str:
        records: list[dict[str, Any]] = []
        for row in rows:
            record: dict[str, Any] = {}
            for col, val in zip(columns, row, strict=False):
                if isinstance(val, (bytes, bytearray, memoryview)):
                    record[col] = bytes(val).hex()
                else:
                    record[col] = val
            records.append(record)
        return json.dumps(records, indent=2, ensure_ascii=False) + "\n"


class SqlInsertExportStrategy(ExportStrategy):
    """SQLite INSERT script export strategy."""

    @property
    def format_name(self) -> str:
        return "SQL"

    @property
    def file_extension(self) -> str:
        return ".sql"

    def export(
        self,
        columns: Sequence[str],
        rows: Sequence[Sequence[Any]],
        *,
        table_name: str | None = None,
    ) -> str:
        target = quote_ident(table_name or "exported_table")
        col_list = ", ".join(quote_ident(c) for c in columns)
        lines: list[str] = ["BEGIN TRANSACTION;"]
        for row in rows:
            vals = ", ".join(format_sql_literal(v) for v in row)
            lines.append(f"INSERT INTO {target} ({col_list}) VALUES ({vals});")
        lines.append("COMMIT;")
        return "\n".join(lines) + "\n"


class ExportStrategyRegistry:
    """Registry mapping format names to ExportStrategy implementations."""

    def __init__(self) -> None:
        self._strategies: dict[str, ExportStrategy] = {}
        for strategy in (
            CsvExportStrategy(),
            TsvExportStrategy(),
            JsonExportStrategy(),
            SqlInsertExportStrategy(),
        ):
            self.register(strategy)

    def register(self, strategy: ExportStrategy) -> None:
        self._strategies[strategy.format_name.upper()] = strategy

    def get(self, format_name: str) -> ExportStrategy:
        key = format_name.upper()
        if key not in self._strategies:
            available = ", ".join(sorted(self._strategies.keys()))
            raise KeyError(f"Unknown export format '{format_name}'. Available: {available}")
        return self._strategies[key]

    def list_formats(self) -> list[str]:
        return list(self._strategies.keys())


class DmlPreviewStrategy(ABC):
    """Abstract strategy for rendering staged DML statements for Commit Preview."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Human-readable preview mode name."""

    @abstractmethod
    def render_script(self, statements: Sequence[SqlStatement]) -> str:
        """Render a transactional SQL preview script."""


class ParameterizedSqlDmlStrategy(DmlPreviewStrategy):
    """Shows bound-parameter SQL with ``?`` placeholders and parameter values."""

    @property
    def name(self) -> str:
        return "Parameterized"

    def render_script(self, statements: Sequence[SqlStatement]) -> str:
        lines = ["BEGIN IMMEDIATE;"]
        for stmt in statements:
            lines.append(stmt.render_parameterized_preview())
        lines.append("COMMIT;")
        return "\n".join(lines)


class InlineLiteralSqlDmlStrategy(DmlPreviewStrategy):
    """Shows SQLite statements with formatted inline literals for copy/inspection."""

    @property
    def name(self) -> str:
        return "Inline SQL"

    def render_script(self, statements: Sequence[SqlStatement]) -> str:
        lines = ["BEGIN IMMEDIATE;"]
        for stmt in statements:
            lines.append(f"{stmt.render_literal_sql()};")
        lines.append("COMMIT;")
        return "\n".join(lines)


_PURE_NEGATIVE_NUMBER_RE = re.compile(r"^-(?:\d+(?:\.\d+)?|\.\d+)$")
_FORMULA_TRIGGER_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _sanitize_spreadsheet_cell(text: str) -> str:
    """Neutralize spreadsheet formula injection (CWE-1236) while keeping negative numbers intact."""
    if not text:
        return text
    if text[0] in _FORMULA_TRIGGER_PREFIXES:
        if text[0] == "-" and _PURE_NEGATIVE_NUMBER_RE.match(text):
            return text
        return "'" + text
    return text


def _stringify_cell(value: Any) -> str:
    if isinstance(value, (bytes, bytearray, memoryview)):
        return f"0x{bytes(value).hex()}"
    return str(value)
