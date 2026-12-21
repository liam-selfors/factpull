"""Record Loader: loads typed rows and the provenance table into DuckDB or PostgreSQL."""

from __future__ import annotations

import dataclasses
import datetime
import decimal
import os
import tempfile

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

_COPY_OPTIONS = (
    "(FORMAT csv, HEADER false, DELIMITER ',', QUOTE '\"', ESCAPE '\"', NULL '', "
    "ALLOW_QUOTED_NULLS false, AUTO_DETECT false, NEW_LINE '\\n', "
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
    columns: list
    types: list
    rows: list
    provenance: list


def _fail(text, logical_type):
    return LoadError(f"cannot convert '{text}' to type {logical_type}")


def convert(text, logical_type):
    if text is None:
        return None
    name = logical_type.split("(", 1)[0]
    try:
        if name == "boolean":
            lowered = text.lower()
            if lowered in ("true", "yes"):
                return True
            if lowered in ("false", "no"):
                return False
            raise _fail(text, logical_type)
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
            if value[10:11] == " ":
                value = value[:10] + "T" + value[11:]
            return datetime.datetime.fromisoformat(value)
    except (ValueError, ArithmeticError) as exc:
        raise _fail(text, logical_type) from exc
    return text


def _quote_ident(name):
    return '"' + name.replace('"', '""') + '"'


def _qualified(schema, table):
    return _quote_ident(schema) + "." + _quote_ident(table)


_CELL_TEXT = {
    bool: lambda v: "true" if v else "false",
    datetime.datetime: lambda v: v.isoformat(sep=" "),
    datetime.date: lambda v: v.isoformat(),
    float: float.__repr__,
}


def _csv_cell(value):
    if type(value) is str:
        return '"' + value.replace('"', '""') + '"'
    if value is None:
        return ""
    to_text = _CELL_TEXT.get(type(value), str)
    return '"' + to_text(value).replace('"', '""') + '"'


def _duckdb_insert(con, tmp, table, columns, rows):
    if not rows:
        return
    cols = ", ".join(_quote_ident(c) for c in columns)
    if len(columns) == 1:
        con.executemany(f"INSERT INTO {table} ({cols}) VALUES (?)", rows)
        return
    path = os.path.join(tmp, "rows.csv")
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.writelines(",".join(map(_csv_cell, row)) + "\n" for row in rows)
    escaped = path.replace("'", "''")
    con.execute(f"COPY {table} ({cols}) FROM '{escaped}' {_COPY_OPTIONS}")


def _postgres_insert(cur, table, columns, rows):
    cols = ", ".join(_quote_ident(c) for c in columns)
    marks = ", ".join(["%s"] * len(columns))
    cur.executemany(f"INSERT INTO {table} ({cols}) VALUES ({marks})", rows)


def _load_all(schema, batches, execute, insert):
    counts = {}
    for batch in batches:
        table = _qualified(schema, batch.entity)
        execute(f"DELETE FROM {table}")
        types = batch.types
        rows = [[convert(c, t) for c, t in zip(row, types)] for row in batch.rows]
        insert(table, batch.columns, rows)
        counts[batch.entity] = len(rows)
    table = _qualified(schema, PROVENANCE_TABLE)
    execute(
        f"CREATE TABLE IF NOT EXISTS {table} ("
        '"entity" varchar, "entity_key" varchar, "field" varchar, '
        '"source_id" varchar, "location" varchar, "quote" varchar, '
        '"confidence" double precision)'
    )
    execute(f"DELETE FROM {table}")
    prov = [
        [p.entity, p.entity_key, p.field, p.source_id, p.location, p.quote, p.confidence]
        for batch in batches
        for p in batch.provenance
    ]
    insert(table, _PROVENANCE_COLUMNS, prov)
    counts[PROVENANCE_TABLE] = len(prov)
    return counts


def load(target, duckdb_path, postgres_url, schema, batches, *, repo_root="."):
    con = None
    try:
        if target == "duckdb":
            con = duckdb.connect(duckdb_path)
            con.begin()
            with tempfile.TemporaryDirectory() as tmp:
                counts = _load_all(
                    schema,
                    batches,
                    con.execute,
                    lambda t, c, r: _duckdb_insert(con, tmp, t, c, r),
                )
        else:
            import psycopg

            con = psycopg.connect(postgres_url)
            cur = con.cursor()
            counts = _load_all(
                schema,
                batches,
                cur.execute,
                lambda t, c, r: _postgres_insert(cur, t, c, r),
            )
        con.commit()
    except LoadError:
        if con is not None:
            con.rollback()
        raise
    except Exception as exc:
        if con is not None:
            con.rollback()
        raise LoadError(f"load failed: {exc}") from exc
    finally:
        if con is not None:
            con.close()
    return counts
