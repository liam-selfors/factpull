# hotdocs-criterion: sha256:8be530965d920a3ff28d1f19e53e0d92b5264fb52877c706cfdd3c18f7999cd3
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


def test_source_to_dict_key_order_and_round_trip():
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
    assert d["source_id"] == "sources/customers.csv"
    assert d["kind"] == "table"
    assert d["path"] == "/w/sources/customers.csv"
    assert d["content_hash"] == "a" * 64
    assert d["media_type"] == "text/csv"
    assert d["meta"] == {"sheet": None}

    rebuilt = fp_records.source_from_dict(d)
    assert isinstance(rebuilt, fp_records.Source)
    assert rebuilt == s
    assert rebuilt == _make_source()


def test_chunk_round_trip_and_page():
    c = _make_chunk()
    d = fp_records.to_dict(c)

    assert isinstance(d, dict)
    assert json.loads(json.dumps(d)) == d
    assert d["page"] == 3
    assert fp_records.to_dict(c)["page"] == 3

    rebuilt = fp_records.chunk_from_dict(fp_records.to_dict(c))
    assert isinstance(rebuilt, fp_records.Chunk)
    assert rebuilt == c
    assert rebuilt == _make_chunk()
    assert field(rebuilt, "page") == 3
    assert field(rebuilt, "text") == "hello"