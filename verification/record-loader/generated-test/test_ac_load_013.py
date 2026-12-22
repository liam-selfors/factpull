# hotdocs-criterion: sha256:29f2c2b4273d1f1899d7704d8a668aa6997b1ec40d8e1b9c1db444d009a231de
import os

import duckdb
import pytest

import record_loader


AUDIT_DDL = (
    "CREATE TABLE main.dmt_audit ("
    "invocation_id VARCHAR PRIMARY KEY, "
    "status VARCHAR, "
    "started_at TIMESTAMPTZ, "
    "manifest_json VARCHAR"
)


def _execute(path, statements):
    con = duckdb.connect(str(path))
    try:
        for stmt in statements:
            con.execute(stmt)
    finally:
        con.close()


def _make_audit(path, rows, extra_column=None):
    ddl = AUDIT_DDL
    if extra_column:
        ddl = ddl + ", " + extra_column
    ddl = ddl + ")"
    stmts = ["SET TimeZone = 'UTC'", ddl]
    for row in rows:
        values = []
        for i, v in enumerate(row):
            if v is None:
                values.append("NULL")
            elif i == 2:
                values.append("TIMESTAMPTZ '" + v + "'")
            else:
                values.append("'" + v.replace("'", "''") + "'")
        stmts.append("INSERT INTO main.dmt_audit VALUES (" + ", ".join(values) + ")")
    _execute(path, stmts)


def _ids(path):
    con = duckdb.connect(str(path), read_only=True)
    try:
        rows = con.execute(
            "SELECT invocation_id FROM main.dmt_audit ORDER BY invocation_id"
        ).fetchall()
    finally:
        con.close()
    return [r[0] for r in rows]


def _snapshot(path):
    con = duckdb.connect(str(path), read_only=True)
    try:
        con.execute("SET TimeZone = 'UTC'")
        tables = con.execute(
            "SELECT table_schema, table_name FROM information_schema.tables "
            "ORDER BY table_schema, table_name"
        ).fetchall()
        result = {}
        for schema, table in tables:
            cols = con.execute(
                "SELECT column_name, data_type FROM information_schema.columns "
                "WHERE table_schema = ? AND table_name = ? ORDER BY ordinal_position",
                [schema, table],
            ).fetchall()
            rows = con.execute(
                'SELECT * FROM "' + schema + '"."' + table + '"'
            ).fetchall()
            result[(schema, table)] = (
                cols,
                sorted(repr(r) for r in rows),
            )
    finally:
        con.close()
    return result


def test_carry_copies_missing_rows_and_is_idempotent(tmp_path):
    prev = tmp_path / "prev.duckdb"
    nxt = tmp_path / "next.duckdb"
    _make_audit(
        prev,
        [
            ("a", "success", "2026-01-01 00:00:00+00", "{}"),
            ("b", "success", "2026-01-02 00:00:00+00", "{}"),
        ],
    )
    _make_audit(nxt, [("c", "success", "2026-01-03 00:00:00+00", "{}")])
    prev_before = _snapshot(prev)

    assert record_loader.carry_audit(str(prev), str(nxt)) == 2
    assert _ids(nxt) == ["a", "b", "c"]
    assert _ids(prev) == ["a", "b"]
    assert _snapshot(prev) == prev_before

    assert record_loader.carry_audit(str(prev), str(nxt)) == 0
    assert _ids(nxt) == ["a", "b", "c"]
    assert _ids(prev) == ["a", "b"]


def test_carry_uses_common_columns_only(tmp_path):
    prev = tmp_path / "prev.duckdb"
    nxt = tmp_path / "next.duckdb"
    _make_audit(
        prev,
        [("a", "success", "2026-01-01 00:00:00+00", "{}", "x")],
        extra_column="note VARCHAR",
    )
    _make_audit(nxt, [], extra_column="steps_total INTEGER")

    assert record_loader.carry_audit(str(prev), str(nxt)) == 1

    con = duckdb.connect(str(nxt), read_only=True)
    try:
        rows = con.execute(
            "SELECT invocation_id, status, steps_total FROM main.dmt_audit"
        ).fetchall()
    finally:
        con.close()
    assert rows == [("a", "success", None)]


def test_prev_without_audit_table_changes_nothing(tmp_path):
    prev = tmp_path / "prev.duckdb"
    nxt = tmp_path / "next.duckdb"
    _execute(prev, ["CREATE TABLE main.other (x INTEGER)", "INSERT INTO main.other VALUES (1)"])
    _make_audit(nxt, [("c", "success", "2026-01-03 00:00:00+00", "{}")])
    before = _snapshot(nxt)

    assert record_loader.carry_audit(str(prev), str(nxt)) == 0
    assert _snapshot(nxt) == before


def test_missing_prev_file_changes_nothing(tmp_path):
    prev = tmp_path / "prev.duckdb"
    nxt = tmp_path / "next.duckdb"
    _make_audit(nxt, [("c", "success", "2026-01-03 00:00:00+00", "{}")])
    before = _snapshot(nxt)
    assert not prev.exists()

    assert record_loader.carry_audit(str(prev), str(nxt)) == 0
    assert _snapshot(nxt) == before
    assert not os.path.exists(str(prev))


def test_next_without_audit_table_changes_nothing(tmp_path):
    prev = tmp_path / "prev.duckdb"
    nxt = tmp_path / "next.duckdb"
    _make_audit(
        prev,
        [
            ("a", "success", "2026-01-01 00:00:00+00", "{}"),
            ("b", "success", "2026-01-02 00:00:00+00", "{}"),
        ],
    )
    _execute(nxt, ["CREATE TABLE main.other (x INTEGER)", "INSERT INTO main.other VALUES (7)"])
    before = _snapshot(nxt)

    assert record_loader.carry_audit(str(prev), str(nxt)) == 0
    assert _snapshot(nxt) == before
    assert _ids(prev) == ["a", "b"]


def test_corrupt_prev_raises_load_error_and_leaves_next(tmp_path):
    prev = tmp_path / "prev.duckdb"
    nxt = tmp_path / "next.duckdb"
    content = b"not a duckdb db!"
    assert len(content) == 16
    prev.write_bytes(content)
    _make_audit(nxt, [("c", "success", "2026-01-03 00:00:00+00", "{}")])
    before = _snapshot(nxt)

    with pytest.raises(record_loader.LoadError):
        record_loader.carry_audit(str(prev), str(nxt))

    assert _snapshot(nxt) == before
    assert _ids(nxt) == ["c"]