"""Record Loader: converts text cells to typed values and loads them, with
their provenance, into DuckDB or PostgreSQL in one transaction."""

import datetime
import decimal
import os
import tempfile
from collections.abc import Iterable
from dataclasses import dataclass

import duckdb

PROVENANCE_TABLE = "factpull_provenance"

__all__ = [
    "RowBatch",
    "ProvenanceRow",
    "convert",
    "load",
    "PROVENANCE_TABLE",
    "LoadError",
]


class LoadError(Exception):
    """Raised when a conversion or a database operation fails."""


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

_BOOLEANS = {"true": True, "yes": True, "false": False, "no": False}


def _to_bool(text):
    return _BOOLEANS[text.lower()]


def _to_timestamp(text):
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    return datetime.datetime.fromisoformat(text.replace(" ", "T", 1))


def _unchanged(text):
    return text


def _converter(logical_type):
    name = logical_type.split("(", 1)[0]
    if name == "boolean":
        return _to_bool
    if name in ("smallint", "integer", "bigint"):
        return int
    if name == "decimal":
        return decimal.Decimal
    if name in ("float32", "float64"):
        return float
    if name == "date":
        return datetime.date.fromisoformat
    if name in ("timestamp", "timestamp_tz"):
        return _to_timestamp
    return _unchanged


def _apply(fn, text, logical_type):
    if text is None:
        return None
    try:
        return fn(text)
    except (ValueError, ArithmeticError, KeyError) as exc:
        raise LoadError(
            f"cannot convert '{text}' to type {logical_type}"
        ) from exc


def convert(text, logical_type):
    return _apply(_converter(logical_type), text, logical_type)


# ------------------------------------------------------------------- helpers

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
    r"""(FORMAT csv, HEADER false, DELIMITER ',', QUOTE '"', ESCAPE '"', """
    r"""NULL '\N', ALLOW_QUOTED_NULLS false, AUTO_DETECT false, """
    r"""NEW_LINE '\n', MAX_LINE_SIZE 100000000)"""
)


def _ident(name):
    return '"' + name.replace('"', '""') + '"'


def _table(schema, name):
    return _ident(schema) + "." + _ident(name)


def _create_provenance_sql(schema):
    return (
        f"CREATE TABLE IF NOT EXISTS {_table(schema, PROVENANCE_TABLE)} ("
        '"entity" varchar, "entity_key" varchar, "field" varchar, '
        '"source_id" varchar, "location" varchar, "quote" varchar, '
        '"confidence" double precision)'
    )


def _converted_rows(batch):
    fns = [_converter(t) for t in batch.types]
    types = batch.types
    for row in batch.rows:
        yield [_apply(fn, text, t) for text, fn, t in zip(row, fns, types)]


def _provenance_values(batches):
    for batch in batches:
        for p in batch.provenance:
            yield (
                p.entity,
                p.entity_key,
                p.field,
                p.source_id,
                p.location,
                p.quote,
                p.confidence,
            )


class _Counter:
    def __init__(self, items):
        self.items = items
        self.count = 0

    def __iter__(self):
        for item in self.items:
            self.count += 1
            yield item


# -------------------------------------------------------------------- duckdb

def _csv_cell(value):
    if value is None:
        return "\\N"
    if value is True:
        text = "true"
    elif value is False:
        text = "false"
    elif isinstance(value, float):
        text = repr(value)
    elif isinstance(value, datetime.datetime):
        text = value.isoformat(sep=" ")
    elif isinstance(value, datetime.date):
        text = value.isoformat()
    else:
        text = str(value)
    return '"' + text.replace('"', '""') + '"'


def _copy(con, table, columns, rows, path):
    count = 0
    with open(path, "w", encoding="utf-8", newline="") as f:
        write = f.write
        for row in rows:
            write(",".join([_csv_cell(v) for v in row]) + "\n")
            count += 1
    if count:
        cols = ", ".join(_ident(c) for c in columns)
        file_literal = path.replace("'", "''")
        con.execute(f"COPY {table} ({cols}) FROM '{file_literal}' {_COPY_OPTIONS}")
    return count


def _load_duckdb(duckdb_path, schema, batches):
    try:
        con = duckdb.connect(duckdb_path)
    except Exception as exc:
        raise LoadError(str(exc)) from exc
    try:
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "rows.csv")
            con.begin()
            con.execute(_create_provenance_sql(schema))
            counts = {}
            for batch in batches:
                table = _table(schema, batch.entity)
                con.execute(f"DELETE FROM {table}")
                counts[batch.entity] = _copy(
                    con, table, batch.columns, _converted_rows(batch), path
                )
            prov_table = _table(schema, PROVENANCE_TABLE)
            con.execute(f"DELETE FROM {prov_table}")
            counts[PROVENANCE_TABLE] = _copy(
                con, prov_table, _PROVENANCE_COLUMNS, _provenance_values(batches), path
            )
            con.commit()
    except Exception as exc:
        con.rollback()
        raise LoadError(str(exc)) from exc
    finally:
        con.close()
    return counts


# ------------------------------------------------------------------ postgres

_OUTSIDE_FK_SQL = """
SELECT n.nspname, c.relname, con.conname, rn.nspname, r.relname
FROM pg_constraint con
JOIN pg_class c ON c.oid = con.conrelid
JOIN pg_namespace n ON n.oid = c.relnamespace
JOIN pg_class r ON r.oid = con.confrelid
JOIN pg_namespace rn ON rn.oid = r.relnamespace
WHERE con.contype = 'f'
  AND rn.nspname = %s AND r.relname = ANY(%s)
  AND NOT (n.nspname = %s AND c.relname = ANY(%s))
ORDER BY n.nspname, c.relname, con.conname
"""

_NOT_DEFERRABLE_FK_SQL = """
SELECT c.relname, con.conname
FROM pg_constraint con
JOIN pg_class c ON c.oid = con.conrelid
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE con.contype = 'f'
  AND n.nspname = %s AND c.relname = ANY(%s)
  AND NOT con.condeferrable
ORDER BY c.relname, con.conname
"""


def _insert_sql(schema, name, columns):
    table = _table(schema, name).replace("%", "%%")
    cols = ", ".join(_ident(c).replace("%", "%%") for c in columns)
    marks = ", ".join(["%s"] * len(columns))
    return f"INSERT INTO {table} ({cols}) VALUES ({marks})"


def _postgres_steps(conn, schema, batches):
    names = list(dict.fromkeys([b.entity for b in batches] + [PROVENANCE_TABLE]))
    counts = {}
    with conn.cursor() as cur:
        # 1. create the provenance table
        cur.execute(_create_provenance_sql(schema))
        # 2. refuse foreign keys from outside the build's tables
        cur.execute(_OUTSIDE_FK_SQL, (schema, names, schema, names))
        outside = cur.fetchall()
        if outside:
            raise LoadError(
                " ".join(
                    f"table {ns}.{rel} refers to {rns}.{target} "
                    f"(foreign key {con}), and a build replaces every row of "
                    "that table; drop the foreign key and build again."
                    for ns, rel, con, rns, target in outside
                )
            )
        # 3. make the build's foreign keys deferred
        cur.execute(_NOT_DEFERRABLE_FK_SQL, (schema, names))
        changed = cur.fetchall()
        for rel, con in changed:
            cur.execute(
                f"ALTER TABLE {_table(schema, rel)} ALTER CONSTRAINT "
                f"{_ident(con)} DEFERRABLE INITIALLY DEFERRED"
            )
        # 4. empty all the build's tables in one statement
        cur.execute(
            "TRUNCATE " + ", ".join("ONLY " + _table(schema, n) for n in names)
        )
        # 5. insert each batch's rows, then the provenance rows
        for batch in batches:
            cur.executemany(
                _insert_sql(schema, batch.entity, batch.columns),
                _converted_rows(batch),
            )
            counts[batch.entity] = len(batch.rows)
        provenance = _Counter(_provenance_values(batches))
        cur.executemany(
            _insert_sql(schema, PROVENANCE_TABLE, _PROVENANCE_COLUMNS), provenance
        )
        counts[PROVENANCE_TABLE] = provenance.count
        # 6. check every foreign key now and restore them
        cur.execute("SET CONSTRAINTS ALL IMMEDIATE")
        for rel, con in changed:
            cur.execute(
                f"ALTER TABLE {_table(schema, rel)} ALTER CONSTRAINT "
                f"{_ident(con)} NOT DEFERRABLE"
            )
    return counts


def _load_postgres(postgres_url, schema, batches):
    import psycopg

    try:
        conn = psycopg.connect(postgres_url)
    except Exception as exc:
        raise LoadError(str(exc)) from exc
    try:
        counts = _postgres_steps(conn, schema, batches)
        conn.commit()
    except Exception as exc:
        conn.rollback()
        raise LoadError(str(exc)) from exc
    finally:
        conn.close()
    return counts


# ---------------------------------------------------------------------- load

def load(target, duckdb_path, postgres_url, schema, batches, *, repo_root="."):
    if target == "postgres":
        return _load_postgres(postgres_url, schema, batches)
    return _load_duckdb(duckdb_path, schema, batches)
