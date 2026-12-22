"""Record Loader: loads typed rows and their provenance into DuckDB or PostgreSQL."""

from __future__ import annotations

import datetime
import decimal
import os
import tempfile
from collections.abc import Iterable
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

_COPY_OPTIONS = (
    "(FORMAT csv, HEADER false, DELIMITER ',', QUOTE '\"', ESCAPE '\"', "
    "NULL '\\N', ALLOW_QUOTED_NULLS false, AUTO_DETECT false, "
    "NEW_LINE '\\n', MAX_LINE_SIZE 100000000)"
)


class LoadError(Exception):
    """Raised when a value cannot be converted or a database operation fails."""


@dataclass(eq=True, kw_only=True, slots=True)
class ProvenanceRow:
    entity: str
    entity_key: str
    field: str
    source_id: str
    location: str
    quote: str
    confidence: float


@dataclass(eq=True, kw_only=True)
class RowBatch:
    entity: str
    columns: list[str]
    types: list[str]
    rows: list[list[str | None]]
    provenance: Iterable[ProvenanceRow]


# ---------------------------------------------------------------- conversion


def _boolean(text):
    value = text.lower()
    if value in ("true", "yes"):
        return True
    if value in ("false", "no"):
        return False
    raise ValueError(text)


def _timestamp(text):
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    if len(text) > 10 and text[10] == " ":
        text = text[:10] + "T" + text[11:]
    return datetime.datetime.fromisoformat(text)


_PARSERS = {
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
    parse = _PARSERS.get(logical_type.split("(", 1)[0].strip())
    if parse is None:
        return _identity

    def conv(text):
        if text is None:
            return None
        try:
            return parse(text)
        except (ValueError, ArithmeticError) as exc:
            raise LoadError(
                f"cannot convert '{text}' to {logical_type}: {exc}"
            ) from None

    return conv


def convert(text: str | None, logical_type: str) -> object:
    return _converter(logical_type)(text)


# ---------------------------------------------------------------- helpers


def _ident(name):
    return '"' + name.replace('"', '""') + '"'


def _table(schema, name):
    return _ident(schema) + "." + _ident(name)


def _literal(text):
    return "'" + text.replace("'", "''") + "'"


def _cell(value):
    if value is None:
        return "\\N"
    kind = type(value)
    if kind is str:
        text = value
    elif kind is bool:
        text = "true" if value else "false"
    elif kind is float:
        text = repr(value)
    elif kind is datetime.datetime:
        text = value.isoformat(sep=" ")
    elif kind is datetime.date:
        text = value.isoformat()
    else:
        text = str(value)
    return '"' + text.replace('"', '""') + '"'


def _write_lines(path, lines):
    count = 0
    with open(path, "w", encoding="utf-8", newline="") as handle:
        for line in lines:
            handle.write(line)
            count += 1
    return count


def _row_lines(batch):
    convs = [_converter(t) for t in batch.types]
    for row in batch.rows:
        yield ",".join([_cell(c(v)) for c, v in zip(convs, row)]) + "\n"


def _provenance_lines(batches):
    for batch in batches:
        for p in batch.provenance:
            yield (
                f"{_cell(p.entity)},{_cell(p.entity_key)},{_cell(p.field)},"
                f"{_cell(p.source_id)},{_cell(p.location)},{_cell(p.quote)},"
                f"{_cell(p.confidence)}\n"
            )


def _create_provenance_sql(schema, double_type):
    return (
        f"CREATE TABLE IF NOT EXISTS {_table(schema, PROVENANCE_TABLE)} ("
        "entity varchar, entity_key varchar, field varchar, source_id varchar, "
        f"location varchar, quote varchar, confidence {double_type})"
    )


# ---------------------------------------------------------------- duckdb


def _copy(con, schema, name, columns, path):
    cols = ", ".join(_ident(c) for c in columns)
    con.execute(
        f"COPY {_table(schema, name)} ({cols}) FROM {_literal(path)} {_COPY_OPTIONS}"
    )


def _load_duckdb(duckdb_path, schema, batches):
    counts = {}
    with tempfile.TemporaryDirectory() as tmp:
        con = duckdb.connect(duckdb_path)
        try:
            con.begin()
            try:
                con.execute(_create_provenance_sql(schema, "double"))
                for index, batch in enumerate(batches):
                    con.execute(f"DELETE FROM {_table(schema, batch.entity)}")
                    path = os.path.join(tmp, f"rows_{index}.csv")
                    count = _write_lines(path, _row_lines(batch))
                    if count:
                        _copy(con, schema, batch.entity, batch.columns, path)
                    counts[batch.entity] = count
                path = os.path.join(tmp, "provenance.csv")
                count = _write_lines(path, _provenance_lines(batches))
                con.execute(f"DELETE FROM {_table(schema, PROVENANCE_TABLE)}")
                if count:
                    _copy(con, schema, PROVENANCE_TABLE, _PROVENANCE_COLUMNS, path)
                counts[PROVENANCE_TABLE] = count
                con.commit()
            except Exception:
                con.rollback()
                raise
        finally:
            con.close()
    return counts


# ---------------------------------------------------------------- postgres

_REFS_SQL = """
SELECT sn.nspname::text, s.relname::text, c.conname::text,
       tn.nspname::text, t.relname::text
FROM pg_constraint c
JOIN pg_class s ON s.oid = c.conrelid
JOIN pg_namespace sn ON sn.oid = s.relnamespace
JOIN pg_class t ON t.oid = c.confrelid
JOIN pg_namespace tn ON tn.oid = t.relnamespace
WHERE c.contype = 'f'
  AND tn.nspname::text = %(schema)s
  AND t.relname::text = ANY(%(tables)s::text[])
  AND NOT (sn.nspname::text = %(schema)s
           AND s.relname::text = ANY(%(tables)s::text[]))
"""

_OWN_FKS_SQL = """
SELECT s.relname::text, c.conname::text
FROM pg_constraint c
JOIN pg_class s ON s.oid = c.conrelid
JOIN pg_namespace sn ON sn.oid = s.relnamespace
WHERE c.contype = 'f'
  AND NOT c.condeferrable
  AND sn.nspname::text = %(schema)s
  AND s.relname::text = ANY(%(tables)s::text[])
"""

_EXISTING_SQL = """
SELECT c.relname::text
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname::text = %(schema)s
  AND c.relname::text = ANY(%(tables)s::text[])
  AND c.relkind IN ('r', 'p')
"""


def _refuse_outside_refs(cur, schema, tables):
    cur.execute(_REFS_SQL, {"schema": schema, "tables": tables})
    refs = sorted(cur.fetchall())
    if refs:
        raise LoadError(
            " ".join(
                f"table {s}.{t} refers to {ts}.{tt} (foreign key {con}), "
                "and a build replaces every row of that table; "
                "drop the foreign key and build again."
                for s, t, con, ts, tt in refs
            )
        )


def _truncate_sql(schema, tables):
    return "TRUNCATE " + ", ".join(f"ONLY {_table(schema, t)}" for t in tables)


def _insert_sql(schema, name, columns):
    cols = ", ".join(_ident(c) for c in columns)
    marks = ", ".join(["%s"] * len(columns))
    return f"INSERT INTO {_table(schema, name)} ({cols}) VALUES ({marks})"


def _load_postgres(postgres_url, schema, batches):
    import psycopg

    tables = list(dict.fromkeys([b.entity for b in batches] + [PROVENANCE_TABLE]))
    counts = {}
    with psycopg.connect(postgres_url) as conn:
        with conn.cursor() as cur:
            cur.execute(_create_provenance_sql(schema, "double precision"))
            _refuse_outside_refs(cur, schema, tables)
            cur.execute(_OWN_FKS_SQL, {"schema": schema, "tables": tables})
            changed = sorted(cur.fetchall())
            for table, name in changed:
                cur.execute(
                    f"ALTER TABLE {_table(schema, table)} ALTER CONSTRAINT "
                    f"{_ident(name)} DEFERRABLE INITIALLY DEFERRED"
                )
            cur.execute(_truncate_sql(schema, tables))
            for batch in batches:
                convs = [_converter(t) for t in batch.types]
                tally = [0]

                def rows(batch=batch, convs=convs, tally=tally):
                    for row in batch.rows:
                        tally[0] += 1
                        yield [c(v) for c, v in zip(convs, row)]

                cur.executemany(_insert_sql(schema, batch.entity, batch.columns), rows())
                counts[batch.entity] = tally[0]
            ptally = [0]

            def provenance():
                for batch in batches:
                    for p in batch.provenance:
                        ptally[0] += 1
                        yield (
                            p.entity,
                            p.entity_key,
                            p.field,
                            p.source_id,
                            p.location,
                            p.quote,
                            p.confidence,
                        )

            cur.executemany(
                _insert_sql(schema, PROVENANCE_TABLE, _PROVENANCE_COLUMNS), provenance()
            )
            counts[PROVENANCE_TABLE] = ptally[0]
            cur.execute("SET CONSTRAINTS ALL IMMEDIATE")
            for table, name in changed:
                cur.execute(
                    f"ALTER TABLE {_table(schema, table)} ALTER CONSTRAINT "
                    f"{_ident(name)} NOT DEFERRABLE"
                )
        conn.commit()
    return counts


# ---------------------------------------------------------------- public API


def load(
    target: str,
    duckdb_path: str,
    postgres_url: str,
    schema: str,
    batches: list[RowBatch],
    *,
    repo_root: str = ".",
) -> dict[str, int]:
    try:
        if target == "duckdb":
            return _load_duckdb(duckdb_path, schema, batches)
        return _load_postgres(postgres_url, schema, batches)
    except LoadError:
        raise
    except Exception as exc:
        raise LoadError(str(exc)) from exc


def empty_tables(
    postgres_url: str,
    schema: str,
    changed: list[str],
    tables: list[str],
    *,
    repo_root: str = ".",
) -> list[str]:
    import psycopg

    candidates = list(dict.fromkeys(list(tables) + [PROVENANCE_TABLE]))
    try:
        with psycopg.connect(postgres_url) as conn:
            with conn.cursor() as cur:
                cur.execute(_EXISTING_SQL, {"schema": schema, "tables": candidates})
                found = {r[0] for r in cur.fetchall()}
                existing = [t for t in candidates if t in found]
                held = set()
                for table in existing:
                    cur.execute(f"SELECT EXISTS (SELECT 1 FROM {_table(schema, table)})")
                    if cur.fetchone()[0]:
                        held.add(table)
                if not any(t in held for t in changed):
                    return []
                _refuse_outside_refs(cur, schema, existing)
                cur.execute(_truncate_sql(schema, existing))
            conn.commit()
    except psycopg.Error as exc:
        raise LoadError(str(exc)) from exc
    return sorted(t for t in held if t != PROVENANCE_TABLE)


_PREVIOUS_ALIAS = "__factpull_previous"

_AUDIT_COLUMNS_SQL = (
    "SELECT column_name FROM duckdb_columns() WHERE database_name = ? "
    "AND schema_name = 'main' AND table_name = 'dmt_audit' ORDER BY column_index"
)


def carry_audit(previous_path: str, next_path: str, *, repo_root: str = ".") -> int:
    if not (os.path.isfile(previous_path) and os.path.isfile(next_path)):
        return 0
    try:
        con = duckdb.connect(next_path)
        try:
            con.execute(
                f"ATTACH {_literal(previous_path)} AS {_ident(_PREVIOUS_ALIAS)} (READ_ONLY)"
            )
            current = con.execute("SELECT current_database()").fetchone()[0]
            next_cols = [r[0] for r in con.execute(_AUDIT_COLUMNS_SQL, [current]).fetchall()]
            prev_cols = {
                r[0] for r in con.execute(_AUDIT_COLUMNS_SQL, [_PREVIOUS_ALIAS]).fetchall()
            }
            if not next_cols or not prev_cols:
                return 0
            cols = [c for c in next_cols if c in prev_cols]
            target = f"{_ident(current)}.main.dmt_audit"
            source = f"{_ident(_PREVIOUS_ALIAS)}.main.dmt_audit"
            sql = (
                f"INSERT INTO {target} ({', '.join(_ident(c) for c in cols)}) "
                f"SELECT {', '.join('p.' + _ident(c) for c in cols)} FROM {source} AS p "
                f"WHERE NOT EXISTS (SELECT 1 FROM {target} AS n "
                'WHERE n."invocation_id" = p."invocation_id") '
                'ORDER BY p."started_at"'
            )
            con.begin()
            try:
                count = con.execute(sql).fetchone()[0]
                con.commit()
            except Exception:
                con.rollback()
                raise
            return count
        finally:
            con.close()
    except duckdb.Error as exc:
        raise LoadError(str(exc)) from exc
