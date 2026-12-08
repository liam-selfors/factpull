# hotdocs-criterion: sha256:11e8b3aeb3c9d69b7ab4983ed6199dc427b315d8b65cd627af9b02c8da190181
"""AC-REC-006: to_dict / *_from_dict round trips for Source and Chunk (R-REC-001)."""

import json

import fp_records


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _make_source():
    return fp_records.Source(
        source_id="sources/customers.csv",
        kind="table",
        path="/w/sources/customers.csv",
        content_hash="a" * 64,
        media_type="text/csv",
        meta={"sheet": None},
    )


def _make_chunk():
    return fp_records.Chunk(
        source_id="sources/memo.md",
        index=2,
        start=10,
        end=15,
        text="hello",
        page=3,
    )


def test_source_to_dict_keys_in_order_and_round_trip():
    s = _make_source()

    d = fp_records.to_dict(s)

    assert isinstance(d, dict)
    assert list(d.keys()) == [
        "source_id",
        "kind",
        "path",
        "content_hash",
        "media_type",
        "meta",
    ]
    # Plain JSON types: survives a JSON round trip unchanged.
    assert json.loads(json.dumps(d)) == d
    assert field(d, "source_id") == "sources/customers.csv"
    assert field(d, "kind") == "table"
    assert field(d, "path") == "/w/sources/customers.csv"
    assert field(d, "content_hash") == "a" * 64
    assert field(d, "media_type") == "text/csv"
    assert field(d, "meta") == {"sheet": None}

    rebuilt = fp_records.source_from_dict(d)

    assert isinstance(rebuilt, fp_records.Source)
    assert rebuilt == s


def test_chunk_round_trip_and_page():
    c = _make_chunk()

    d = fp_records.to_dict(c)
    rebuilt = fp_records.chunk_from_dict(d)

    assert isinstance(rebuilt, fp_records.Chunk)
    assert rebuilt == c
    assert isinstance(d, dict)
    assert json.loads(json.dumps(d)) == d
    assert field(d, "page") == 3
    assert fp_records.to_dict(c)["page"] == 3