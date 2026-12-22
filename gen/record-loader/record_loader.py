"""Record loader: converts text cells to typed values and loads them, with
their provenance, into the tables dmt deployed (DuckDB or PostgreSQL)."""

from __future__ import annotations

import datetime
import decimal
import functools
import os
import tempfile
from dataclasses import dataclass
from typing import Iterable

import duckdb

__all__ = [
    "RowBatch",
    "ProvenanceRow",
    "convert",
    "load",
    "empty_tables",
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


class LoadError(Exception):
    """Raised when a value cannot be converted or a load fails."""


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
    columns: list[str]
    types: list[str]
    rows: list[list[str | None]]
    provenance: Iterable[ProvenanceRow]


# ---------------------------------------------------------------------------
# Conversion
# ---------------------------------------------------------------------------

_BOOLEANS = {"true": True, "yes": True, "false": False, "no": False}


def _to_bool(text):
    value = _BOOLEANS.get(text.lower())
    if value is None:
        raise ValueError(text)
    return value


def _to_timestamp(text):
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    return datetime.datetime.fromisoformat(text.replace(" ", "T", 1))


def _unchanged(text):
    return text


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


@functools.lru_cache(maxsize=None)
def _converter(logical_type):
    return _CONVERTERS.get(logical_type.split("(", 1)[0], _unchanged)


def convert(text: str | None, logical_type: str) -> object:
    if text is None:
        return None
    try:
        return _converter(logical_type)(text)
    except (ValueError, ArithmeticError) as exc:
        raise LoadError(
            f"cannot convert '{text}' to {logical_type}: {exc}"
        ) from exc


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------


def _ident(name):
    return '"' + name.replace('"', '""') + '"'


def _table(schema, name):
    return _ident(schema) + "." + _ident(name)


def _create_provenance_sql(schema, double_type):
    columns = ", ".join(
        f"{_ident(c)} varchar" for c in _PROVENANCE_COLUMNS[:-1]
    )
    return (
        f"CREATE TABLE IF NOT EXISTS {_table(schema, PROVENANCE_TABLE)} "
        f"({columns}, {_ident('confidence')} {double_type})"
    )


def _converted_rows(batch):
    types = batch.types
    for row in batch.rows:
        yield [convert(text, typ) for text, typ in zip(row, types)]


def _provenance_rows(batches):
    for batch in batches:
        try:
            it = iter(batch.provenance)
        except Exception as exc:
            raise LoadError(
                f"reading the provenance of {batch.entity} failed: {exc}"
            ) from exc
        while True:
            try:
                p = next(it)
            except StopIteration:
                break
            except Exception as exc:
                raise LoadError(
                    f"reading the provenance of {batch.entity} failed: {exc}"
                ) from exc
            yield (
                p.entity,
                p.entity_key,
                p.field,
                p.source_id,
                p.location,
                p.quote,
                p.confidence,
            )


class _Counted:
    def __init__(self, items):
        self.items = items
        self.n = 0

    def __iter__(self):
        for item in self.items:
            self.n += 1
            yield item


# ---------------------------------------------------------------------------
# DuckDB
# ---------------------------------------------------------------------------


def _cell(value):
    if value is None:
        return "\\N"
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


def _write_csv(path, rows):
    n = 0
    try:
        with open(path, "w", encoding="utf-8", newline="") as f:
            for row in rows:
                f.write(",".join([_cell(v) for v in row]) + "\n")
                n += 1
    except UnicodeEncodeError as exc:
        raise LoadError(f"a cell cannot be written as UTF-8: {exc}") from exc
    return n


def _copy_sql(table, columns, path):
    cols = ", ".join(_ident(c) for c in columns)
    file = path.replace("'", "''")
    return (
        f"COPY {table} ({cols}) FROM '{file}' "
        r"""(FORMAT csv, HEADER false, DELIMITER ',', QUOTE '"', ESCAPE '"', """
        r"NULL '\N', ALLOW_QUOTED_NULLS false, AUTO_DETECT false, "
        r"NEW_LINE '\n', MAX_LINE_SIZE 100000000)"
    )


def _fill_duckdb(con, schema, batches, tmp):
    counts = {}
    con.execute(_create_provenance_sql(schema, "double"))
    path = os.path.join(tmp, "rows.csv")
    for batch in batches:
        table = _table(schema, batch.entity)
        con.execute(f"DELETE FROM {table}")
        n = _write_csv(path, _converted_rows(batch))
        if n:
            con.execute(_copy_sql(table, batch.columns, path))
        counts[batch.entity] = n
    table = _table(schema, PROVENANCE_TABLE)
    con.execute(f"DELETE FROM {table}")
    n = _write_csv(path, _provenance_rows(batches))
    if n:
        con.execute(_copy_sql(table, _PROVENANCE_COLUMNS, path))
    counts[PROVENANCE_TABLE] = n
    return counts


def _load_duckdb(duckdb_path, schema, batches):
    try:
        con = duckdb.connect(duckdb_path)
    except duckdb.Error as exc:
        raise LoadError(str(exc)) from exc
    try:
        with tempfile.TemporaryDirectory() as tmp:
            con.execute("BEGIN TRANSACTION")
            try:
                counts = _fill_duckdb(con, schema, batches, tmp)
            except BaseException:
                con.execute("ROLLBACK")
                raise
            con.execute("COMMIT")
    except duckdb.Error as exc:
        raise LoadError(str(exc)) from exc
    finally:
        con.close()
    return counts


# ---------------------------------------------------------------------------
# PostgreSQL
# ---------------------------------------------------------------------------

_OUTSIDE_FKS_SQL = """
SELECT sn.nspname, s.relname, c.conname, tn.nspname, t.relname
FROM pg_constraint c
JOIN pg_class s ON s.oid = c.conrelid
JOIN pg_namespace sn ON sn.oid = s.relnamespace
JOIN pg_class t ON t.oid = c.confrelid
JOIN pg_namespace tn ON tn.oid = t.relnamespace
WHERE c.contype = 'f'
  AND tn.nspname = %s AND t.relname = ANY(%s)
  AND NOT (sn.nspname = %s AND s.relname = ANY(%s))
ORDER BY sn.nspname, s.relname, c.conname
"""

_IMMEDIATE_FKS_SQL = """
SELECT t.relname, c.conname
FROM pg_constraint c
JOIN pg_class t ON t.oid = c.conrelid
JOIN pg_namespace n ON n.oid = t.relnamespace
WHERE c.contype = 'f' AND NOT c.condeferrable
  AND n.nspname = %s AND t.relname = ANY(%s)
ORDER BY t.relname, c.conname
"""

_EXISTING_SQL = """
SELECT c.relname
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = %s AND c.relname = ANY(%s) AND c.relkind IN ('r', 'p')
"""


def _refuse_outside_fks(cur, schema, names):
    cur.execute(_OUTSIDE_FKS_SQL, (schema, names, schema, names))
    found = cur.fetchall()
    if found:
        raise LoadError(
            " ".join(
                f"table {s}.{t} refers to {ts}.{tt} (foreign key {c}), and a "
                f"build replaces every row of that table; drop the foreign "
                f"key and build again."
                for s, t, c, ts, tt in found
            )
        )


def _truncate_sql(schema, names):
    return "TRUNCATE " + ", ".join(
        "ONLY " + _table(schema, name) for name in names
    )


def _insert_sql(table, columns):
    cols = ", ".join(_ident(c) for c in columns)
    marks = ", ".join(["%s"] * len(columns))
    return f"INSERT INTO {table} ({cols}) VALUES ({marks})"


def _fill_postgres(conn, schema, batches):
    names = list(dict.fromkeys([b.entity for b in batches] + [PROVENANCE_TABLE]))
    counts = {}
    with conn.cursor() as cur:
        cur.execute(_create_provenance_sql(schema, "double precision"))
        _refuse_outside_fks(cur, schema, names)
        cur.execute(_IMMEDIATE_FKS_SQL, (schema, names))
        changed = cur.fetchall()
        for table, constraint in changed:
            cur.execute(
                f"ALTER TABLE {_table(schema, table)} ALTER CONSTRAINT "
                f"{_ident(constraint)} DEFERRABLE INITIALLY DEFERRED"
            )
        cur.execute(_truncate_sql(schema, names))
        for batch in batches:
            rows = _Counted(_converted_rows(batch))
            cur.executemany(
                _insert_sql(_table(schema, batch.entity), batch.columns), rows
            )
            counts[batch.entity] = rows.n
        provenance = _Counted(_provenance_rows(batches))
        cur.executemany(
            _insert_sql(_table(schema, PROVENANCE_TABLE), _PROVENANCE_COLUMNS),
            provenance,
        )
        counts[PROVENANCE_TABLE] = provenance.n
        cur.execute("SET CONSTRAINTS ALL IMMEDIATE")
        for table, constraint in changed:
            cur.execute(
                f"ALTER TABLE {_table(schema, table)} ALTER CONSTRAINT "
                f"{_ident(constraint)} NOT DEFERRABLE"
            )
    return counts


def _connect_postgres(postgres_url):
    import psycopg

    try:
        conn = psycopg.connect(postgres_url, autocommit=True)
    except psycopg.Error as exc:
        raise LoadError(str(exc)) from exc
    return psycopg, conn


def _load_postgres(postgres_url, schema, batches):
    psycopg, conn = _connect_postgres(postgres_url)
    try:
        with conn.transaction():
            counts = _fill_postgres(conn, schema, batches)
    except psycopg.Error as exc:
        raise LoadError(str(exc)) from exc
    finally:
        conn.close()
    return counts


def _empty(conn, schema, changed, tables):
    candidates = list(dict.fromkeys(list(tables) + [PROVENANCE_TABLE]))
    with conn.cursor() as cur:
        cur.execute(_EXISTING_SQL, (schema, candidates))
        present = {r[0] for r in cur.fetchall()}
        existing = [name for name in candidates if name in present]
        held = set()
        for name in existing:
            cur.execute(f"SELECT EXISTS (SELECT 1 FROM {_table(schema, name)})")
            if cur.fetchone()[0]:
                held.add(name)
        if not any(name in held for name in changed):
            return []
        _refuse_outside_fks(cur, schema, existing)
        cur.execute(_truncate_sql(schema, existing))
    return sorted(held - {PROVENANCE_TABLE})


# ---------------------------------------------------------------------------
# Public functions
# ---------------------------------------------------------------------------


def load(
    target: str,
    duckdb_path: str,
    postgres_url: str,
    schema: str,
    batches: list[RowBatch],
    *,
    repo_root: str = ".",
) -> dict[str, int]:
    if target == "duckdb":
        return _load_duckdb(duckdb_path, schema, batches)
    return _load_postgres(postgres_url, schema, batches)


def empty_tables(
    postgres_url: str,
    schema: str,
    changed: list[str],
    tables: list[str],
    *,
    repo_root: str = ".",
) -> list[str]:
    psycopg, conn = _connect_postgres(postgres_url)
    try:
        with conn.transaction():
            return _empty(conn, schema, changed, tables)
    except psycopg.Error as exc:
        raise LoadError(str(exc)) from exc
    finally:
        conn.close()
