"""Record loader: converts text cells to typed values and loads them, plus
the provenance table, into DuckDB or PostgreSQL in one transaction."""

from __future__ import annotations

import datetime
import decimal
import itertools
import os
import tempfile
from dataclasses import dataclass
from typing import Iterable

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
    "(FORMAT csv, HEADER false, DELIMITER ',', QUOTE '\"', ESCAPE '\"', "
    "NULL '\\N', ALLOW_QUOTED_NULLS false, AUTO_DETECT false, "
    "NEW_LINE '\\n', MAX_LINE_SIZE 100000000)"
)


class LoadError(Exception):
    pass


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


# ---------------------------------------------------------------- conversion

def _boolean(text):
    low = text.lower()
    if low in ("true", "yes"):
        return True
    if low in ("false", "no"):
        return False
    raise ValueError(text)


def _timestamp(text):
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    text = text.replace(" ", "T", 1)
    return datetime.datetime.fromisoformat(text)


_FUNCTIONS = {
    "boolean": _boolean,
    "smallint": int,
    "integer": int,
    "bigint": int,
    "decimal": decimal.Decimal,
    "float32": float,
    "float64": float,
    "date": datetime.date.fromisoformat,
    "timestamp": _timestamp,
    "timestamp_tz": _timestamp,
}


def _identity(text):
    return text


def _converter(logical_type):
    fn = _FUNCTIONS.get(logical_type.split("(", 1)[0].strip())
    if fn is None:
        return _identity

    def conv(text):
        if text is None:
            return None
        try:
            return fn(text)
        except (ValueError, ArithmeticError):
            raise LoadError(
                f"cannot convert '{text}' to {logical_type}"
            ) from None

    return conv


def convert(text: str | None, logical_type: str) -> object:
    return _converter(logical_type)(text)


# ------------------------------------------------------------------- loading

def _ident(name):
    return '"' + name.replace('"', '""') + '"'


def _table(schema, name):
    return _ident(schema) + "." + _ident(name)


def _fmt(v):
    if v is None:
        return "\\N"
    t = type(v)
    if t is str:
        s = v
    elif t is bool:
        s = "true" if v else "false"
    elif t is float:
        s = repr(v)
    elif t is datetime.datetime:
        s = v.isoformat(sep=" ")
    elif t is datetime.date:
        s = v.isoformat()
    else:
        s = str(v)
    return '"' + s.replace('"', '""') + '"'


def _load_all(con, schema, batches, write, double_type):
    counts = {}
    for batch in batches:
        table = _table(schema, batch.entity)
        con.execute(f"DELETE FROM {table}")
        convs = [_converter(t) for t in batch.types]
        rows = ([c(x) for c, x in zip(convs, row)] for row in batch.rows)
        counts[batch.entity] = write(table, batch.columns, rows)
    ptable = _table(schema, PROVENANCE_TABLE)
    col_defs = ", ".join(
        _ident(c) + (" " + double_type if c == "confidence" else " varchar")
        for c in _PROVENANCE_COLUMNS
    )
    con.execute(f"CREATE TABLE IF NOT EXISTS {ptable} ({col_defs})")
    con.execute(f"DELETE FROM {ptable}")
    prov = (
        (p.entity, p.entity_key, p.field, p.source_id, p.location, p.quote,
         p.confidence)
        for batch in batches
        for p in batch.provenance
    )
    counts[PROVENANCE_TABLE] = write(ptable, _PROVENANCE_COLUMNS, prov)
    return counts


def _load_duckdb(duckdb_path, schema, batches):
    import duckdb

    try:
        con = duckdb.connect(duckdb_path)
    except duckdb.Error as e:
        raise LoadError(str(e)) from e
    try:
        con.begin()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                seq = itertools.count()

                def write(table, columns, rows):
                    path = os.path.join(tmp, f"{next(seq)}.csv")
                    count = 0
                    with open(path, "w", encoding="utf-8", newline="") as f:
                        for row in rows:
                            f.write(",".join(map(_fmt, row)) + "\n")
                            count += 1
                    if count:
                        cols = ", ".join(_ident(c) for c in columns)
                        lit = path.replace("'", "''")
                        con.execute(
                            f"COPY {table} ({cols}) FROM '{lit}' {_COPY_OPTIONS}"
                        )
                    return count

                counts = _load_all(con, schema, batches, write, "double")
            con.commit()
        except Exception as e:
            con.rollback()
            raise LoadError(str(e)) from e
    finally:
        con.close()
    return counts


def _load_postgres(postgres_url, schema, batches):
    import psycopg

    try:
        con = psycopg.connect(postgres_url)
    except psycopg.Error as e:
        raise LoadError(str(e)) from e
    try:
        try:
            def write(table, columns, rows):
                n = 0

                def counted():
                    nonlocal n
                    for r in rows:
                        n += 1
                        yield r

                cols = ", ".join(_ident(c) for c in columns)
                marks = ", ".join(["%s"] * len(columns))
                with con.cursor() as cur:
                    cur.executemany(
                        f"INSERT INTO {table} ({cols}) VALUES ({marks})",
                        counted(),
                    )
                return n

            counts = _load_all(con, schema, batches, write, "double precision")
            con.commit()
        except Exception as e:
            con.rollback()
            raise LoadError(str(e)) from e
    finally:
        con.close()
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
    if target == "postgres":
        return _load_postgres(postgres_url, schema, batches)
    return _load_duckdb(duckdb_path, schema, batches)


__all__ = [
    "RowBatch",
    "ProvenanceRow",
    "convert",
    "load",
    "PROVENANCE_TABLE",
    "LoadError",
]
