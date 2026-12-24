# hotdocs-criterion: sha256:9c740d9bf00d2d98d2aabe333cca60797ce93180942afde0a5118176bb038a99
import json
import types

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


STUB_REPLY = {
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


def test_ac_cpipe_001_build_conversations_reads_skips_extracts_and_models(tmp_path):
    src_dir = tmp_path / "sources"
    src_dir.mkdir()
    vtt_path = src_dir / "b.vtt"
    vtt_path.write_text(
        "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Fred owns the plan.\n",
        encoding="utf-8",
    )
    csv_path = src_dir / "a.csv"
    csv_path.write_text("id,name\n1,Ada\n", encoding="utf-8")
    zip_path = src_dir / "c.zip"
    zip_path.write_bytes(b"this is not a zip file at all\n")

    b = types.SimpleNamespace(source_id="sources/b.vtt", path=str(vtt_path), media_type="text/vtt")
    a = types.SimpleNamespace(source_id="sources/a.csv", path=str(csv_path), media_type="text/csv")
    c = types.SimpleNamespace(source_id="sources/c.zip", path=str(zip_path), media_type="application/zip")
    sources = [b, a, c]

    log_path = tmp_path / "calls.log"

    def stub(system, user, schema, *, model, cache_dir=None, **kwargs):
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"model": model, "user": user}) + "\n")
        return json.loads(json.dumps(STUB_REPLY))

    # Then: is_conversation_source
    assert conversation_pipeline.is_conversation_source(b) is True
    assert conversation_pipeline.is_conversation_source(c) is True
    assert conversation_pipeline.is_conversation_source(a) is False

    result = conversation_pipeline.build_conversations(sources, model="m", call=stub)

    # And: skipped
    skipped = [list(entry) for entry in field(result, "skipped")]
    assert len(skipped) == 1
    assert skipped[0][0] == "sources/c.zip"
    assert isinstance(skipped[0][1], str)
    assert "not a Slack export" in skipped[0][1]

    # And: the stub was called once
    assert log_path.exists()
    lines = [ln for ln in log_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(lines) == 1

    # And: the "fact" batch has one row whose message_id is "sources/b.vtt#1"
    batches = field(result, "batches")
    fact_batches = [bt for bt in batches if field(bt, "entity") == "fact"]
    assert len(fact_batches) == 1
    fact_batch = fact_batches[0]
    columns = list(field(fact_batch, "columns"))
    rows = list(field(fact_batch, "rows"))
    assert len(rows) == 1
    assert rows[0][columns.index("message_id")] == "sources/b.vtt#1"

    # And: model entity type names
    model = field(result, "model")
    names = [field(et, "name") for et in field(model, "entity_types")]
    assert "conversation" in names
    assert "message" in names
    assert "action_item" in names