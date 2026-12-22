# hotdocs-criterion: sha256:de513df3915bdf366d9d4186a1440c4f5017ce58565867c3fa56a5f945f1ca94
import datetime
import decimal
import os
import tempfile

import pytest

import record_loader

duckdb = pytest.importorskip("duckdb")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _to_utc(value):
    if value is None:
        return None
    assert isinstance(value, datetime.datetime)
    if value.tzinfo is None:
        return value.replace(tzinfo=datetime.timezone.utc)
    return value.astimezone(datetime.timezone.utc)


def test_ac_load_007_duckdb_copy_round_trips_every_cell_and_leaves_no_temp_file(tmp_path, monkeypatch):
    db_dir = tmp_path / "db"
    db_dir.mkdir()
    path = str(db_dir / "build.duckdb")

    con = duckdb.connect(path)
    try:
        con.execute(
            'CREATE TABLE main.notes (note_id INTEGER, body VARCHAR, amount DECIMAL(10,2), '
            'seen TIMESTAMPTZ, ok BOOLEAN, day DATE)'
        )
    finally:
        con.close()

    x_dir = tmp_path / "X"
    x_dir.mkdir()
    assert os.listdir(str(x_dir)) == []
    monkeypatch.setattr(tempfile, "tempdir", str(x_dir))

    provenance = [
        record_loader.ProvenanceRow(
            entity="notes",
            entity_key="2",
            field="body",
            source_id="s.csv",
            location="row 2, column body",
            quote="",
            confidence=1.0,
        )
    ]
    batch = record_loader.RowBatch(
        entity="notes",
        columns=["note_id", "body", "amount", "seen", "ok", "day"],
        types=["integer", "string(64)", "decimal(10,2)", "timestamp_tz", "boolean", "date"],
        rows=[
            ["1", "say \"hi\", then\nleave", "12.50", "2025-03-01T09:30:00Z", "yes", "2025-03-01"],
            ["2", "", None, None, "no", None],
            ["3", None, "0.10", "2025-03-01 11:30:00+02:00", None, "2025-12-31"],
        ],
        provenance=provenance,
    )

    result = record_loader.load("duckdb", path, "", "main", [batch])

    assert dict(result) == {"notes": 3, "factpull_provenance": 1}

    con = duckdb.connect(path)
    try:
        rows = con.execute(
            'SELECT note_id, body, amount, seen, ok, day FROM main.notes ORDER BY note_id'
        ).fetchall()
        prov = con.execute(
            'SELECT quote, quote IS NULL FROM main.factpull_provenance'
        ).fetchall()
    finally:
        con.close()

    assert len(rows) == 3
    utc = datetime.timezone.utc
    expected = [
        (1, 'say "hi", then\nleave', decimal.Decimal("12.50"),
         datetime.datetime(2025, 3, 1, 9, 30, 0, tzinfo=utc), True, datetime.date(2025, 3, 1)),
        (2, "", None, None, False, None),
        (3, None, decimal.Decimal("0.10"),
         datetime.datetime(2025, 3, 1, 9, 30, 0, tzinfo=utc), None, datetime.date(2025, 12, 31)),
    ]
    for got, want in zip(rows, expected):
        note_id, body, amount, seen, ok, day = got
        w_id, w_body, w_amount, w_seen, w_ok, w_day = want
        assert note_id == w_id
        assert body == w_body
        if w_body is None:
            assert body is None
        else:
            assert isinstance(body, str)
        if w_amount is None:
            assert amount is None
        else:
            assert isinstance(amount, decimal.Decimal)
            assert amount == w_amount
        assert _to_utc(seen) == w_seen
        if w_ok is None:
            assert ok is None
        else:
            assert ok is w_ok
        assert day == w_day

    assert len(prov) == 1
    assert prov[0][0] == ""
    assert prov[0][1] is False

    assert os.listdir(str(x_dir)) == []