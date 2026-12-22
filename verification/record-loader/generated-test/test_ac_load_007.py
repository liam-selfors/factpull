# hotdocs-criterion: sha256:0e964b6b576c2f3445b12ea938322ded1549235add2978491491b36d35555c3b
import datetime
import os
import tempfile
from decimal import Decimal

import duckdb

import record_loader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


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

    expected_epoch = datetime.datetime(2025, 3, 1, 9, 30, 0, tzinfo=datetime.timezone.utc).timestamp()

    con = duckdb.connect(path)
    try:
        rows = con.execute(
            'SELECT note_id, body, amount, epoch(seen), ok, day FROM main.notes ORDER BY note_id'
        ).fetchall()
        prov = con.execute(
            'SELECT entity, entity_key, field, source_id, location, quote, confidence '
            'FROM main.factpull_provenance'
        ).fetchall()
    finally:
        con.close()

    assert len(rows) == 3

    r1, r2, r3 = rows
    assert r1[0] == 1
    assert r1[1] == 'say "hi", then\nleave'
    assert isinstance(r1[2], Decimal) and r1[2] == Decimal("12.50")
    assert r1[3] is not None and float(r1[3]) == expected_epoch
    assert r1[4] is True
    assert r1[5] == datetime.date(2025, 3, 1)

    assert r2[0] == 2
    assert r2[1] == ""
    assert r2[1] is not None
    assert r2[2] is None
    assert r2[3] is None
    assert r2[4] is False
    assert r2[5] is None

    assert r3[0] == 3
    assert r3[1] is None
    assert isinstance(r3[2], Decimal) and r3[2] == Decimal("0.10")
    assert r3[3] is not None and float(r3[3]) == expected_epoch
    assert r3[4] is None
    assert r3[5] == datetime.date(2025, 12, 31)

    assert len(prov) == 1
    assert prov[0][5] is not None
    assert prov[0][5] == ""

    assert os.listdir(str(x_dir)) == []