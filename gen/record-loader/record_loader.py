"""Record loader: converts text cells to typed values and loads them, with
their provenance, into DuckDB or PostgreSQL tables."""

from __future__ import annotations

import datetime
import decimal
import os
import tempfile
from dataclasses import dataclass

import duckdb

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

_PROVENANCE_DDL_COLUMNS = (
    '"entity" varchar, "entity_key" varchar, "field" varchar, '
    '"source_id" varchar, "location" varchar, "quote" varchar, '
    '"confidence" double'
)


class LoadError(Exception):
    """Raised when a value cannot be converted or a database operation fails."""


@dataclass(eq=True, slots=True)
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


_INT_TYPES = ("smallint", "integer", "bigint")
_FLOAT_TYPES = ("float32", "float64")
_TIMESTAMP_TYPES = ("timestamp", "timestamp_tz")


def _convert_by_name(text: str, name: str) -> object:
    if name == "boolean":
        lowered = text.lower()
        if lowered in ("true", "yes"):
            return True
        if lowered in ("false", "no"):
            return False
        raise ValueError(text)
    if name in _INT_TYPES:
        return int(text)
    if name == "decimal":
        return decimal.Decimal(text)
    if name in _FLOAT_TYPES:
        return float(text)
    if name == "date":
        return datetime.date.fromisoformat(text)
    if name in _TIMESTAMP_TYPES:
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        return datetime.datetime.fromisoformat(text.replace(" ", "T", 1))
    return text


def convert(text: str | None, logical_type: str) -> object:
    if text is None:
        return None
    name = logical_type.split("(", 1)[0].strip()
    try:
        return _convert_by_name(text, name)
    except (ValueError, ArithmeticError) as exc:
        raise LoadError(f"cannot convert '{text}' to {logical_type}") from exc


def _quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _table_name(schema: str, table: str) -> str:
    return _quote_ident(schema) + "." + _quote_ident(table)


def _convert_batches(batches: list) -> list:
    """Return a list of (entity, columns, converted_rows) per batch."""
    result = []
    for batch in batches:
        types = batch.types
        converted = [
            [convert(cell, types[i]) for i, cell in enumerate(row)]
            for row in batch.rows
        ]
        result.append((batch.entity, batch.columns, converted))
    return result


def _provenance_rows(batches: list) -> list:
    return [
        [p.entity, p.entity_key, p.field, p.source_id, p.location, p.quote, p.confidence]
        for batch in batches
        for p in batch.provenance
    ]


def _csv_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        text = "true" if value else "false"
    elif isinstance(value, datetime.datetime):
        text = value.isoformat(sep=" ")
    elif isinstance(value, datetime.date):
        text = value.isoformat()
    elif isinstance(value, float):
        text = repr(value)
    else:
        text = str(value)
    return '"' + text.replace('"', '""') + '"'


def _duckdb_insert(con, tmpdir: str, index: int, table: str, columns: list, rows: list) -> None:
    if not rows:
        return
    column_list = ", ".join(_quote_ident(c) for c in columns)
    if len(columns) == 1:
        con.executemany(f"INSERT INTO {table} ({column_list}) VALUES (?)", rows)
        return
    path = os.path.join(tmpdir, f"t{index}.csv")
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.writelines(",".join([_csv_text(v) for v in row]) + "\n" for row in rows)
    quoted_path = path.replace("'", "''")
    con.execute(
        f"COPY {table} ({column_list}) FROM '{quoted_path}' "
        "(FORMAT csv, HEADER false, DELIMITER ',', QUOTE '\"', ESCAPE '\"', "
        "NULL '', ALLOW_QUOTED_NULLS false)"
    )


def _load_duckdb(duckdb_path: str, schema: str, converted: list, provenance: list) -> None:
    try:
        con = duckdb.connect(duckdb_path)
    except duckdb.Error as exc:
        raise LoadError(str(exc)) from exc
    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            try:
                con.execute("BEGIN TRANSACTION")
                prov_table = _table_name(schema, PROVENANCE_TABLE)
                con.execute(f"CREATE TABLE IF NOT EXISTS {prov_table} ({_PROVENANCE_DDL_COLUMNS})")
                for index, (entity, columns, rows) in enumerate(converted):
                    table = _table_name(schema, entity)
                    con.execute(f"DELETE FROM {table}")
                    _duckdb_insert(con, tmpdir, index, table, columns, rows)
                con.execute(f"DELETE FROM {prov_table}")
                _duckdb_insert(con, tmpdir, len(converted), prov_table, _PROVENANCE_COLUMNS, provenance)
                con.execute("COMMIT")
            except duckdb.Error as exc:
                con.execute("ROLLBACK")
                raise LoadError(str(exc)) from exc
    finally:
        con.close()


def _pg_insert(cur, table: str, columns: list, rows: list) -> None:
    if not rows:
        return
    column_list = ", ".join(_quote_ident(c) for c in columns)
    placeholders = ", ".join(["%s"] * len(columns))
    cur.executemany(f"INSERT INTO {table} ({column_list}) VALUES ({placeholders})", rows)


def _load_postgres(postgres_url: str, schema: str, converted: list, provenance: list) -> None:
    import psycopg

    try:
        conn = psycopg.connect(postgres_url)
    except psycopg.Error as exc:
        raise LoadError(str(exc)) from exc
    try:
        try:
            with conn.cursor() as cur:
                prov_table = _table_name(schema, PROVENANCE_TABLE)
                cur.execute(f"CREATE TABLE IF NOT EXISTS {prov_table} ({_PROVENANCE_DDL_COLUMNS})")
                for entity, columns, rows in converted:
                    table = _table_name(schema, entity)
                    cur.execute(f"DELETE FROM {table}")
                    _pg_insert(cur, table, columns, rows)
                cur.execute(f"DELETE FROM {prov_table}")
                _pg_insert(cur, prov_table, _PROVENANCE_COLUMNS, provenance)
            conn.commit()
        except psycopg.Error as exc:
            conn.rollback()
            raise LoadError(str(exc)) from exc
    finally:
        conn.close()


def load(
    target: str,
    duckdb_path: str,
    postgres_url: str,
    schema: str,
    batches: list,
    *,
    repo_root: str = ".",
) -> dict:
    converted = _convert_batches(batches)
    provenance = _provenance_rows(batches)
    if target == "duckdb":
        _load_duckdb(duckdb_path, schema, converted, provenance)
    else:
        _load_postgres(postgres_url, schema, converted, provenance)
    counts = {}
    for entity, _columns, rows in converted:
        counts[entity] = len(rows)
    counts[PROVENANCE_TABLE] = len(provenance)
    return counts
