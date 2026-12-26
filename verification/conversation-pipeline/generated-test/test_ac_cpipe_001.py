# hotdocs-criterion: sha256:37bebed083dd71f8242b9775c490fe9d9ad42fad0ee23a1d38618328c3913e61
"""AC-CPIPE-001: build_conversations picks readers, skips failing sources,
chunks, extracts and models as the interface's Steps state."""

import types

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _make_sources(tmp_path):
    src_dir = tmp_path / "sources"
    src_dir.mkdir()
    vtt = src_dir / "b.vtt"
    vtt.write_text(
        "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Fred owns the plan.\n",
        encoding="utf-8",
    )
    csv = src_dir / "a.csv"
    csv.write_text("id,name\n1,x\n", encoding="utf-8")
    zp = src_dir / "c.zip"
    zp.write_bytes(b"this is definitely not a zip file\n")

    b = types.SimpleNamespace(source_id="sources/b.vtt", path=str(vtt), media_type="text/vtt")
    a = types.SimpleNamespace(source_id="sources/a.csv", path=str(csv), media_type="text/csv")
    c = types.SimpleNamespace(source_id="sources/c.zip", path=str(zp), media_type="application/zip")
    return b, a, c


REPLY = {
    "facts": [
        {
            "kind": "entity",
            "entity_type": "action_item",
            "entity_name": "Prepare plan",
            "quote": "Fred owns the plan",
            "confidence": 0.9,
        },
        {
            "kind": "entity",
            "entity_type": "risk",
            "entity_name": "x",
            "quote": "not there",
            "confidence": 0.9,
        },
    ]
}


def test_ac_cpipe_001(tmp_path):
    b, a, c = _make_sources(tmp_path)
    sources = [b, a, c]

    calls = []

    def stub(system, user, schema, model=None, cache_dir=None, **kwargs):
        calls.append({"system": system, "user": user, "schema": schema,
                      "model": model, "cache_dir": cache_dir})
        return {"facts": [dict(f) for f in REPLY["facts"]]}

    assert conversation_pipeline.is_conversation_source(b) is True
    assert conversation_pipeline.is_conversation_source(c) is True
    assert conversation_pipeline.is_conversation_source(a) is False

    result = conversation_pipeline.build_conversations(sources, model="m", call=stub)

    # skipped
    skipped = [list(entry) for entry in field(result, "skipped")]
    assert len(skipped) == 1, skipped
    assert skipped[0][0] == "sources/c.zip"
    assert len(skipped[0]) == 2
    assert "not a Slack export" in skipped[0][1]

    # the stub was called once: extract's one chunk; link_supersedes makes no call
    assert len(calls) == 1, calls

    # fact batch has one row whose message_id is "sources/b.vtt#1"
    batches = field(result, "batches")
    fact_batches = [bt for bt in batches if field(bt, "entity") == "fact"]
    assert len(fact_batches) == 1
    fact_batch = fact_batches[0]
    columns = list(field(fact_batch, "columns"))
    rows = [list(r) for r in field(fact_batch, "rows")]
    assert len(rows) == 1, rows
    assert rows[0][columns.index("message_id")] == "sources/b.vtt#1"

    # model's entity type names
    model = field(result, "model")
    names = [field(et, "name") for et in field(model, "entity_types")]
    assert "conversation" in names
    assert "message" in names
    assert "action_item" in names