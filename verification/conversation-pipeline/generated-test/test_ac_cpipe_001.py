# hotdocs-criterion: sha256:9c740d9bf00d2d98d2aabe333cca60797ce93180942afde0a5118176bb038a99
import types

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_cpipe_001(tmp_path):
    src_dir = tmp_path / "sources"
    src_dir.mkdir()
    vtt_path = src_dir / "b.vtt"
    vtt_path.write_text(
        "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Fred owns the plan.\n",
        encoding="utf-8",
    )
    csv_path = src_dir / "a.csv"
    csv_path.write_text("a,b\n1,2\n", encoding="utf-8")
    zip_path = src_dir / "c.zip"
    zip_path.write_bytes(b"this is not a zip file")

    b = types.SimpleNamespace(source_id="sources/b.vtt", path=str(vtt_path), media_type="text/vtt")
    a = types.SimpleNamespace(source_id="sources/a.csv", path=str(csv_path), media_type="text/csv")
    c = types.SimpleNamespace(source_id="sources/c.zip", path=str(zip_path), media_type="application/zip")
    sources = [b, a, c]

    calls = []

    def stub(system, user, schema, *args, **kwargs):
        calls.append((system, user, schema, args, kwargs))
        return {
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

    assert conversation_pipeline.is_conversation_source(b) is True
    assert conversation_pipeline.is_conversation_source(c) is True
    assert conversation_pipeline.is_conversation_source(a) is False

    result = conversation_pipeline.build_conversations(sources, model="m", call=stub)

    skipped = field(result, "skipped")
    assert len(skipped) == 1
    entry = list(skipped[0])
    assert len(entry) == 2
    assert entry[0] == "sources/c.zip"
    assert "not a Slack export" in entry[1]

    assert len(calls) == 1

    batches = field(result, "batches")
    fact_batches = [bt for bt in batches if field(bt, "entity") == "fact"]
    assert len(fact_batches) == 1
    fact_batch = fact_batches[0]
    rows = field(fact_batch, "rows")
    assert len(rows) == 1
    columns = list(field(fact_batch, "columns"))
    assert rows[0][columns.index("message_id")] == "sources/b.vtt#1"

    model = field(result, "model")
    names = [field(et, "name") for et in field(model, "entity_types")]
    assert "conversation" in names
    assert "message" in names
    assert "action_item" in names