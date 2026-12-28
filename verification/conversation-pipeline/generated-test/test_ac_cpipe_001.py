# hotdocs-criterion: sha256:4b9957f35af0c0131d912f386b106bfc2216eb983d992775e5ae2f6d8e055c72
import types

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_cpipe_001_build_conversations(tmp_path):
    sources_dir = tmp_path / "sources"
    sources_dir.mkdir()
    vtt = sources_dir / "b.vtt"
    vtt.write_text(
        "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Fred owns the plan.\n",
        encoding="utf-8",
    )
    csv = sources_dir / "a.csv"
    csv.write_text("id,name\n1,x\n", encoding="utf-8")
    zf = sources_dir / "c.zip"
    zf.write_bytes(b"this is not a zip file at all")

    b = types.SimpleNamespace(source_id="sources/b.vtt", path=str(vtt), media_type="text/vtt")
    a = types.SimpleNamespace(source_id="sources/a.csv", path=str(csv), media_type="text/csv")
    c = types.SimpleNamespace(source_id="sources/c.zip", path=str(zf), media_type="application/zip")
    sources = [b, a, c]

    calls = []

    def stub(*args, **kwargs):
        calls.append((args, kwargs))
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

    skipped = [list(entry) for entry in field(result, "skipped")]
    assert len(skipped) == 1
    assert skipped[0][0] == "sources/c.zip"
    assert "not a Slack export" in skipped[0][1]

    assert len(calls) == 1

    batches = field(result, "batches")
    fact_batches = [bt for bt in batches if field(bt, "entity") == "fact"]
    assert len(fact_batches) == 1
    fact_batch = fact_batches[0]
    columns = list(field(fact_batch, "columns"))
    rows = list(field(fact_batch, "rows"))
    assert len(rows) == 1
    assert rows[0][columns.index("message_id")] == "sources/b.vtt#1"

    model = field(result, "model")
    names = [field(et, "name") for et in field(model, "entity_types")]
    assert "conversation" in names
    assert "message" in names
    assert "action_item" in names