# hotdocs-criterion: sha256:e01d3ffa1f8f3b7205965cac2fd4c772fe70974fb6054f1a30a6d320a19eb20e
"""AC-REC-006: to_dict / *_from_dict round trip for Source and Chunk (R-REC-001)."""

import json

import fp_records


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_source_to_dict_keys_in_order_and_round_trip():
    s = fp_records.Source(
        source_id="sources/customers.csv",
        kind="table",
        path="/w/sources/customers.csv",
        content_hash="a" * 64,
        media_type="text/csv",
        meta={"sheet": None},
    )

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
    # Plain JSON types: serializes and reloads to the same dict.
    assert json.loads(json.dumps(d)) == d
    assert d["source_id"] == "sources/customers.csv"
    assert d["kind"] == "table"
    assert d["path"] == "/w/sources/customers.csv"
    assert d["content_hash"] == "a" * 64
    assert d["media_type"] == "text/csv"
    assert d["meta"] == {"sheet": None}
    assert type(d["meta"]) is dict

    rebuilt = fp_records.source_from_dict(d)
    assert isinstance(rebuilt, fp_records.Source)
    assert rebuilt == s
    assert field(rebuilt, "meta") == {"sheet": None}


def test_chunk_round_trip_and_page():
    c = fp_records.Chunk(
        source_id="sources/memo.md",
        index=2,
        start=10,
        end=15,
        text="hello",
        page=3,
    )

    d = fp_records.to_dict(c)
    assert isinstance(d, dict)
    assert json.loads(json.dumps(d)) == d
    assert d["page"] == 3
    assert type(d["page"]) is int

    rebuilt = fp_records.chunk_from_dict(fp_records.to_dict(c))
    assert isinstance(rebuilt, fp_records.Chunk)
    assert rebuilt == c
    assert fp_records.to_dict(c)["page"] == 3