# hotdocs-criterion: sha256:e653fad6e3ed1dde3bf328bd02648935e932d4d3fe7be7fe45edc207b12186d1
import datetime
import decimal
import tempfile

import duckdb

import record_loader


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


UTC = datetime.timezone.utc


def _same_instant(value, expected_utc_naive):
    """Compare a TIMESTAMPTZ read-back with an expected UTC instant."""
    if value is None:
        return False
    if isinstance(value, datetime.datetime):
        if value.tzinfo is not None:
            return value == expected_utc_naive.replace(tzinfo=UTC)
        return value == expected_utc_naive
    return False


def test_ac_load_007_duckdb_csv_copy_round_trips_cells_and_leaves_no_temp_file(tmp_path, monkeypatch):
    db_dir = tmp_path / "db"
    db_dir.mkdir()
    db_path = str(db_dir / "target.duckdb")

    con = duckdb.connect(db_path)
    try:
        con.execute(
            'CREATE TABLE main.notes (note_id INTEGER, body VARCHAR, amount DECIMAL(10,2), '
            'seen TIMESTAMPTZ, ok BOOLEAN, day DATE)'
        )
    finally:
        con.close()

    body1 = 'say "hi", then\nleave'
    batch = record_loader.RowBatch(
        entity="notes",
        columns=["note_id", "body", "amount", "seen", "ok", "day"],
        types=["integer", "string(64)", "decimal(10,2)", "timestamp_tz", "boolean", "date"],
        rows=[
            ["1", body1, "12.50", "2025-03-01T09:30:00Z", "yes", "2025-03-01"],
            ["2", "", None, None, "no", None],
            ["3", None, "0.10", "2025-03-01 11:30:00+02:00", None, "2025-12-31"],
        ],
        provenance=[
            record_loader.ProvenanceRow(
                entity="notes",
                entity_key="2",
                field="body",
                source_id="s.csv",
                location="row 2, column body",
                quote="",
                confidence=1.0,
            )
        ],
    )

    x_dir = tmp_path / "X"
    x_dir.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(x_dir))

    result = record_loader.load("duckdb", db_path, "", "main", [batch])

    assert field(result, "notes") == 3
    assert field(result, "factpull_provenance") == 1
    assert dict(result) == {"notes": 3, "factpull_provenance": 1}

    assert list(x_dir.iterdir()) == []

    con = duckdb.connect(db_path, read_only=True)
    try:
        try:
            con.execute("SET TimeZone='UTC'")
        except Exception:
            pass
        rows = con.execute(
            'SELECT note_id, body, amount, seen, ok, day FROM main.notes ORDER BY note_id'
        ).fetchall()
        prov = con.execute(
            'SELECT entity, entity_key, field, source_id, location, quote, confidence '
            'FROM main.factpull_provenance'
        ).fetchall()
    finally:
        con.close()

    assert len(rows) == 3

    r1, r2, r3 = rows
    expected_seen = datetime.datetime(2025, 3, 1, 9, 30, 0)

    assert r1[0] == 1
    assert r1[1] == body1
    assert r1[2] == decimal.Decimal("12.50")
    assert _same_instant(r1[3], expected_seen), r1[3]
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
    assert r3[2] == decimal.Decimal("0.10")
    assert _same_instant(r3[3], expected_seen), r3[3]
    assert r3[4] is None
    assert r3[5] == datetime.date(2025, 12, 31)

    assert len(prov) == 1
    p = prov[0]
    assert p[5] is not None
    assert p[5] == ""
    assert p[0] == "notes"
    assert p[1] == "2"
    assert p[2] == "body"
    assert p[3] == "s.csv"
    assert p[4] == "row 2, column body"
    assert p[6] == 1.0