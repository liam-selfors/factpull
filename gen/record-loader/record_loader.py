"""Record Loader: converts text cells to typed values and loads them, with
their provenance, into the tables dmt deployed (DuckDB or PostgreSQL)."""

from __future__ import annotations

import datetime
import decimal
from dataclasses import dataclass

import duckdb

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

__all__ = [
    "RowBatch",
    "ProvenanceRow",
    "convert",
    "load",
    "PROVENANCE_TABLE",
    "LoadError",
]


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


# ---------------------------------------------------------------- conversion

_BOOLEANS = {"true": True, "yes": True, "false": False, "no": False}


def _to_bool(text: str) -> bool:
    return _BOOLEANS[text.lower()]


def _to_timestamp(text: str) -> datetime.datetime:
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    return datetime.datetime.fromisoformat(text.replace(" ", "T", 1))


_CONVERTERS = {
    "boolean": _to_bool,
    "smallint": int,
    "integer": int,
    "bigint": int,
    "decimal": decimal.Decimal,
    "float32": float,
    "float64": float,
    "date": datetime.date.fromisoformat,
    "timestamp": _to_timestamp,
    "timestamp_tz": _to_timestamp,
}


def convert(text, logical_type: str):
    if text is None:
        return None
    func = _CONVERTERS.get(logical_type.split("(", 1)[0].strip())
    if func is None:
        return text
    try:
        return func(text)
    except (ValueError, KeyError, ArithmeticError) as exc:
        raise LoadError(
            f"cannot convert {text!r} to logical type {logical_type}"
        ) from exc


# ------------------------------------------------------------------- loading


def _quote(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _table(schema: str, name: str) -> str:
    return f"{_quote(schema)}.{_quote(name)}"


def _create_provenance_sql(schema: str) -> str:
    cols = ", ".join(f"{_quote(n)} {t}" for n, t in _PROVENANCE_COLUMNS)
    return f"CREATE TABLE IF NOT EXISTS {_table(schema, PROVENANCE_TABLE)} ({cols})"


def _load_duckdb(duckdb_path, schema, plan, prov_rows):
    try:
        con = duckdb.connect(duckdb_path)
    except duckdb.Error as exc:
        raise LoadError(f"cannot connect to DuckDB: {exc}") from exc
    try:
        con.begin()
        for entity, columns, rows in plan:
            table = _table(schema, entity)
            con.execute(f"DELETE FROM {table}")
            col_sql = ", ".join(_quote(c) for c in columns)
            sel_sql = ", ".join("unnest(?)" for _ in columns)
            con.execute(
                f"INSERT INTO {table} ({col_sql}) SELECT {sel_sql}",
                [[row[i] for row in rows] for i in range(len(columns))],
            )
        con.execute(_create_provenance_sql(schema))
        ptable = _table(schema, PROVENANCE_TABLE)
        con.execute(f"DELETE FROM {ptable}")
        pcols = ", ".join(_quote(n) for n, _ in _PROVENANCE_COLUMNS)
        psel = ", ".join("unnest(?)" for _ in _PROVENANCE_COLUMNS)
        con.execute(
            f"INSERT INTO {ptable} ({pcols}) SELECT {psel}",
            [[row[i] for row in prov_rows] for i in range(len(_PROVENANCE_COLUMNS))],
        )
        con.commit()
    except duckdb.Error as exc:
        con.rollback()
        raise LoadError(f"DuckDB error: {exc}") from exc
    finally:
        con.close()


def _load_postgres(postgres_url, schema, plan, prov_rows):
    import psycopg

    try:
        conn = psycopg.connect(postgres_url)
    except psycopg.Error as exc:
        raise LoadError(f"cannot connect to PostgreSQL: {exc}") from exc
    try:
        with conn.cursor() as cur:
            for entity, columns, rows in plan:
                table = _table(schema, entity)
                cur.execute(f"DELETE FROM {table}")
                col_sql = ", ".join(_quote(c) for c in columns)
                ph = ", ".join("%s" for _ in columns)
                cur.executemany(
                    f"INSERT INTO {table} ({col_sql}) VALUES ({ph})", rows
                )
            cur.execute(_create_provenance_sql(schema))
            ptable = _table(schema, PROVENANCE_TABLE)
            cur.execute(f"DELETE FROM {ptable}")
            pcols = ", ".join(_quote(n) for n, _ in _PROVENANCE_COLUMNS)
            pph = ", ".join("%s" for _ in _PROVENANCE_COLUMNS)
            cur.executemany(
                f"INSERT INTO {ptable} ({pcols}) VALUES ({pph})", prov_rows
            )
        conn.commit()
    except psycopg.Error as exc:
        conn.rollback()
        raise LoadError(f"PostgreSQL error: {exc}") from exc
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
    plan = []
    counts = {}
    for batch in batches:
        types = batch.types
        rows = [
            [convert(cell, t) for cell, t in zip(row, types)] for row in batch.rows
        ]
        plan.append((batch.entity, batch.columns, rows))
        counts[batch.entity] = len(rows)
    prov_rows = [
        (p.entity, p.entity_key, p.field, p.source_id, p.location, p.quote, p.confidence)
        for batch in batches
        for p in batch.provenance
    ]
    if target == "postgres":
        _load_postgres(postgres_url, schema, plan, prov_rows)
    else:
        _load_duckdb(duckdb_path, schema, plan, prov_rows)
    counts[PROVENANCE_TABLE] = len(prov_rows)
    return counts
