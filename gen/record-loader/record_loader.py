"""Record Loader: converts text cells to typed values and loads rows and
provenance into the tables dmt deployed (DuckDB or PostgreSQL)."""

from __future__ import annotations

import dataclasses
import datetime
import decimal
import os
import re
import tempfile
from typing import Iterable

import duckdb

__all__ = [
    "RowBatch",
    "ProvenanceRow",
    "convert",
    "load",
    "PROVENANCE_TABLE",
    "LoadError",
]

PROVENANCE_TABLE = "factpull_provenance"

_PROVENANCE_COLUMNS = [
    "entity",
    "entity_key",
    "field",
    "source_id",
    "location",
    "quote",
    "confidence",
]

_PROVENANCE_DDL = (
    '"entity" varchar, "entity_key" varchar, "field" varchar, '
    '"source_id" varchar, "location" varchar, "quote" varchar, '
    '"confidence" double'
)

_COPY_OPTIONS = (
    "(FORMAT csv, HEADER false, DELIMITER ',', QUOTE '\"', ESCAPE '\"', "
    "NULL '', ALLOW_QUOTED_NULLS false, AUTO_DETECT false, NEW_LINE '\\n', "
    "MAX_LINE_SIZE 100000000)"
)


class LoadError(Exception):
    """Raised when a value cannot be converted or a load fails."""


@dataclasses.dataclass(eq=True, slots=True)
class ProvenanceRow:
    entity: str
    entity_key: str
    field: str
    source_id: str
    location: str
    quote: str
    confidence: float


@dataclasses.dataclass(eq=True)
class RowBatch:
    entity: str
    columns: list[str]
    types: list[str]
    rows: list[list[str | None]]
    provenance: Iterable[ProvenanceRow]


_INT_TYPES = {"smallint", "integer", "bigint"}
_FLOAT_TYPES = {"float32", "float64"}
_TIMESTAMP_TYPES = {"timestamp", "timestamp_tz"}
_BOOLEANS = {"true": True, "yes": True, "false": False, "no": False}


def _convert_value(text: str, name: str) -> object:
    if name == "boolean":
        return _BOOLEANS[text.lower()]
    if name in _INT_TYPES:
        return int(text)
    if name == "decimal":
        return decimal.Decimal(text)
    if name in _FLOAT_TYPES:
        return float(text)
    if name == "date":
        return datetime.date.fromisoformat(text)
    if name in _TIMESTAMP_TYPES:
        fixed = re.sub(r"Z\Z", "+00:00", text)
        fixed = re.sub(r"\A(\d{4}-\d{2}-\d{2}) ", r"\1T", fixed)
        return datetime.datetime.fromisoformat(fixed)
    return text


def convert(text: str | None, logical_type: str) -> object:
    """Convert one text cell to the value of its logical type."""
    if text is None:
        return None
    name = logical_type.split("(", 1)[0].strip()
    try:
        return _convert_value(text, name)
    except (ValueError, KeyError, ArithmeticError) as exc:
        raise LoadError(
            f"cannot convert '{text}' to {logical_type}: {exc}"
        ) from exc


def _quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _table(schema: str, name: str) -> str:
    return f"{_quote_ident(schema)}.{_quote_ident(name)}"


def _column_list(columns: list[str]) -> str:
    return ", ".join(_quote_ident(c) for c in columns)


def _cell_text(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, datetime.datetime):
        return value.isoformat(sep=" ")
    if isinstance(value, datetime.date):
        return value.isoformat()
    if isinstance(value, float):
        return repr(value)
    return str(value)


def _csv_cell(value: object) -> str:
    if value is None:
        return ""
    return '"' + _cell_text(value).replace('"', '""') + '"'


def _csv_line(values: Iterable[object]) -> str:
    return ",".join(_csv_cell(v) for v in values) + "\n"


def _converted_rows(batch: RowBatch):
    types = list(batch.types)
    for row in batch.rows:
        yield [convert(cell, t) for cell, t in zip(row, types)]


def _provenance_values(batches: list[RowBatch]):
    for batch in batches:
        for p in batch.provenance:
            yield [
                p.entity,
                p.entity_key,
                p.field,
                p.source_id,
                p.location,
                p.quote,
                p.confidence,
            ]


def _duckdb_copy(con, table: str, columns: list[str], rows, path: str) -> int:
    count = 0
    with open(path, "w", encoding="utf-8", newline="") as fh:
        for values in rows:
            fh.write(_csv_line(values))
            count += 1
    if count:
        file_literal = path.replace("'", "''")
        con.execute(
            f"COPY {table} ({_column_list(columns)}) FROM '{file_literal}' "
            f"{_COPY_OPTIONS}"
        )
    return count


def _duckdb_insert(con, table: str, columns: list[str], rows) -> int:
    count = 0
    placeholders = ", ".join("?" for _ in columns)
    sql = f"INSERT INTO {table} ({_column_list(columns)}) VALUES ({placeholders})"
    for values in rows:
        con.execute(sql, values)
        count += 1
    return count


def _load_duckdb(con, schema: str, batches: list[RowBatch]) -> dict[str, int]:
    counts: dict[str, int] = {}
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "rows.csv")
        for batch in batches:
            table = _table(schema, batch.entity)
            columns = list(batch.columns)
            con.execute(f"DELETE FROM {table}")
            rows = _converted_rows(batch)
            if len(columns) == 1:
                counts[batch.entity] = _duckdb_insert(con, table, columns, rows)
            else:
                counts[batch.entity] = _duckdb_copy(con, table, columns, rows, path)
        prov = _table(schema, PROVENANCE_TABLE)
        con.execute(f"CREATE TABLE IF NOT EXISTS {prov} ({_PROVENANCE_DDL})")
        con.execute(f"DELETE FROM {prov}")
        counts[PROVENANCE_TABLE] = _duckdb_copy(
            con, prov, _PROVENANCE_COLUMNS, _provenance_values(batches), path
        )
    return counts


def _pg_insert(cur, table: str, columns: list[str], rows) -> int:
    counter = [0]

    def counted():
        for values in rows:
            counter[0] += 1
            yield values

    placeholders = ", ".join("%s" for _ in columns)
    cur.executemany(
        f"INSERT INTO {table} ({_column_list(columns)}) VALUES ({placeholders})",
        counted(),
    )
    return counter[0]


def _load_postgres(con, schema: str, batches: list[RowBatch]) -> dict[str, int]:
    counts: dict[str, int] = {}
    cur = con.cursor()
    for batch in batches:
        table = _table(schema, batch.entity)
        cur.execute(f"DELETE FROM {table}")
        counts[batch.entity] = _pg_insert(
            cur, table, list(batch.columns), _converted_rows(batch)
        )
    prov = _table(schema, PROVENANCE_TABLE)
    cur.execute(f"CREATE TABLE IF NOT EXISTS {prov} ({_PROVENANCE_DDL})")
    cur.execute(f"DELETE FROM {prov}")
    counts[PROVENANCE_TABLE] = _pg_insert(
        cur, prov, _PROVENANCE_COLUMNS, _provenance_values(batches)
    )
    return counts


def load(
    target: str,
    duckdb_path: str,
    postgres_url: str,
    schema: str,
    batches: list[RowBatch],
    *,
    repo_root: str = ".",
) -> dict[str, int]:
    """Replace each batch's entity rows and the provenance table, in one
    transaction, and return the row counts per table."""
    try:
        if target == "postgres":
            import psycopg

            con = psycopg.connect(postgres_url)
        else:
            con = duckdb.connect(duckdb_path)
    except Exception as exc:
        raise LoadError(f"cannot connect: {exc}") from exc
    try:
        if target == "postgres":
            counts = _load_postgres(con, schema, batches)
        else:
            con.begin()
            counts = _load_duckdb(con, schema, batches)
        con.commit()
        return counts
    except Exception as exc:
        con.rollback()
        err = exc if isinstance(exc, LoadError) else LoadError(str(exc))
        raise err from exc
    finally:
        con.close()
