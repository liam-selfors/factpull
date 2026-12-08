# hotdocs-criterion: sha256:b95d325287da84333e567d68ab805386d59123cdbe2d28db10f7b484cd0edb81
"""AC-REC-006: to_dict key order and *_from_dict round trip for Source and Chunk."""

import json

import fp_records


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_source():
    return fp_records.Source(
        source_id="sources/customers.csv",
        kind="table",
        path="/w/sources/customers.csv",
        content_hash="a" * 64,
        media_type="text/csv",
        meta={"sheet": None},
    )


def make_chunk():
    return fp_records.Chunk(
        source_id="sources/memo.md",
        index=2,
        start=10,
        end=15,
        text="hello",
        page=3,
    )


def test_source_to_dict_key_order():
    s = make_source()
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


def test_source_to_dict_values_are_plain_json():
    s = make_source()
    d = fp_records.to_dict(s)
    assert d["source_id"] == "sources/customers.csv"
    assert d["kind"] == "table"
    assert d["path"] == "/w/sources/customers.csv"
    assert d["content_hash"] == "a" * 64
    assert d["media_type"] == "text/csv"
    assert isinstance(d["meta"], dict)
    assert d["meta"] == {"sheet": None}
    # Plain JSON types: round-trips through json unchanged.
    assert json.loads(json.dumps(d)) == d


def test_source_from_dict_round_trip_equals_original():
    s = make_source()
    d = fp_records.to_dict(s)
    back = fp_records.source_from_dict(d)
    assert back == s
    assert isinstance(back, fp_records.Source)
    assert field(back, "meta") == {"sheet": None}


def test_chunk_round_trip_equals_original():
    c = make_chunk()
    back = fp_records.chunk_from_dict(fp_records.to_dict(c))
    assert back == c
    assert isinstance(back, fp_records.Chunk)


def test_chunk_to_dict_page_is_3():
    c = make_chunk()
    d = fp_records.to_dict(c)
    assert isinstance(d, dict)
    assert d["page"] == 3
    assert list(d.keys()) == ["source_id", "index", "start", "end", "text", "page"]
    assert json.loads(json.dumps(d)) == d