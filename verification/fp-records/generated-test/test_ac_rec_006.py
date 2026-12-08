# hotdocs-criterion: sha256:d49b7d1f6a986f1a135ea7a741efb48eedad01caa45c82cffa92431ad6657c2c
"""AC-REC-006: to_dict key order and round-trip for Source and Chunk (R-REC-001)."""

import fp_records


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_source_to_dict_key_order_and_round_trip():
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

    rebuilt = fp_records.chunk_from_dict(fp_records.to_dict(c))

    assert isinstance(rebuilt, fp_records.Chunk)
    assert rebuilt == c

    d = fp_records.to_dict(c)
    assert d["page"] == 3
    assert type(d["page"]) is int