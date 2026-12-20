"""Record Loader: converts text cells to typed values and loads them, with
their provenance, into the tables dmt deployed (DuckDB or PostgreSQL)."""

from __future__ import annotations

import datetime
import decimal
from dataclasses import dataclass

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
    ("entity", "varchar"),
    ("entity_key", "varchar"),
    ("field", "varchar"),
    ("source_id", "varchar"),
    ("location", "varchar"),
    ("quote", "varchar"),
    ("confidence", "double"),
]

_CHUNK_ROWS = 1000


class LoadError(Exception):
    """Raised when a value cannot be converted or a database operation fails."""


@dataclass(eq=True)
class ProvenanceRow:
    entity: str
    entity_key: str
    field: str
    source_id: str
    location: str
    quote: str
    confidence: float


@dataclass(eq=True)
class RowBatch:
    entity: str
    columns: list
    types: list
    rows: list
    provenance: list


def _convert(text: str, name: str):
    if name == "boolean":
        lowered = text.lower()
        if lowered in ("true", "yes"):
            return True
        if lowered in ("false", "no"):
            return False
        raise ValueError(text)
    if name in ("smallint", "integer", "bigint"):
        return int(text)
    if name == "decimal":
        return decimal.Decimal(text)
    if name in ("float32", "float64"):
        return float(text)
    if name == "date":
        return datetime.date.fromisoformat(text)
    if name in ("timestamp", "timestamp_tz"):
        value = text
        if value.endswith("Z"):
            value = value[:-1] + "+00:00"
        value = value.replace(" ", "T", 1)
        return datetime.datetime.fromisoformat(value)
    return text


def convert(text, logical_type: str):
    if text is None:
        return None
    name = logical_type.split("(", 1)[0].strip()
    try:
        return _convert(text, name)
    except (ValueError, TypeError, decimal.InvalidOperation) as exc:
        raise LoadError(
            f"cannot convert {text!r} to {logical_type}"
        ) from exc


def _quote(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'


def _insert(cursor, placeholder: str, table: str, columns: list, rows: list) -> None:
    if not rows:
        return
    column_sql = ", ".join(_quote(c) for c in columns)
    row_sql = "(" + ", ".join([placeholder] * len(columns)) + ")"
    for start in range(0, len(rows), _CHUNK_ROWS):
        chunk = rows[start:start + _CHUNK_ROWS]
        sql = (
            f"INSERT INTO {table} ({column_sql}) VALUES "
            + ", ".join([row_sql] * len(chunk))
        )
        params = [value for row in chunk for value in row]
        cursor.execute(sql, params)


def _run(cursor, placeholder: str, schema: str, batches: list) -> dict:
    counts: dict = {}
    for batch in batches:
        table = f"{_quote(schema)}.{_quote(batch.entity)}"
        types = list(batch.types)
        converted = [
            [convert(cell, types[i]) for i, cell in enumerate(row)]
            for row in batch.rows
        ]
        cursor.execute(f"DELETE FROM {table}")
        _insert(cursor, placeholder, table, list(batch.columns), converted)
        counts[batch.entity] = len(converted)

    prov_table = f"{_quote(schema)}.{_quote(PROVENANCE_TABLE)}"
    column_defs = ", ".join(f"{_quote(n)} {t}" for n, t in _PROVENANCE_COLUMNS)
    cursor.execute(f"CREATE TABLE IF NOT EXISTS {prov_table} ({column_defs})")
    cursor.execute(f"DELETE FROM {prov_table}")
    prov_rows = [
        [p.entity, p.entity_key, p.field, p.source_id, p.location, p.quote,
         p.confidence]
        for batch in batches
        for p in batch.provenance
    ]
    _insert(cursor, placeholder, prov_table,
            [n for n, _ in _PROVENANCE_COLUMNS], prov_rows)
    counts[PROVENANCE_TABLE] = len(prov_rows)
    return counts


def _load_duckdb(duckdb_path: str, schema: str, batches: list) -> dict:
    import duckdb

    try:
        conn = duckdb.connect(duckdb_path)
    except Exception as exc:
        raise LoadError(str(exc)) from exc
    try:
        conn.execute("BEGIN TRANSACTION")
        try:
            counts = _run(conn, "?", schema, batches)
            conn.execute("COMMIT")
        except LoadError:
            conn.execute("ROLLBACK")
            raise
        except Exception as exc:
            conn.execute("ROLLBACK")
            raise LoadError(str(exc)) from exc
        return counts
    finally:
        conn.close()


def _load_postgres(postgres_url: str, schema: str, batches: list) -> dict:
    import psycopg

    try:
        conn = psycopg.connect(postgres_url)
    except Exception as exc:
        raise LoadError(str(exc)) from exc
    try:
        try:
            with conn.cursor() as cursor:
                counts = _run(cursor, "%s", schema, batches)
            conn.commit()
        except LoadError:
            conn.rollback()
            raise
        except Exception as exc:
            conn.rollback()
            raise LoadError(str(exc)) from exc
        return counts
    finally:
        conn.close()


def load(target: str, duckdb_path: str, postgres_url: str, schema: str,
         batches: list, *, repo_root: str = ".") -> dict:
    if target == "duckdb":
        return _load_duckdb(duckdb_path, schema, batches)
    return _load_postgres(postgres_url, schema, batches)
