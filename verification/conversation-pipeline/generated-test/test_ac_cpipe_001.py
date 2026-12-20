# hotdocs-criterion: sha256:9cb477d5c67c6ac991d1ce7f23b56980fc634cdd7093fd315c23cbdf0eaa26db
import copy
import types

import conversation_pipeline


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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_sources(root):
    folder = root / "sources"
    folder.mkdir()

    vtt = folder / "b.vtt"
    vtt.write_bytes(
        "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Fred owns the plan.\n".encode("utf-8")
    )

    csv = folder / "a.csv"
    csv.write_bytes(b"a,b\n1,2\n")

    bad_zip = folder / "c.zip"
    bad_zip.write_bytes(b"this is not a zip file at all")

    return [
        types.SimpleNamespace(source_id="sources/b.vtt", path=str(vtt), media_type="text/vtt"),
        types.SimpleNamespace(source_id="sources/a.csv", path=str(csv), media_type="text/csv"),
        types.SimpleNamespace(source_id="sources/c.zip", path=str(bad_zip), media_type="application/zip"),
    ]


def test_ac_cpipe_001_build_conversations_reads_skips_extracts_and_models(tmp_path, monkeypatch):
    sources = make_sources(tmp_path)
    monkeypatch.chdir(tmp_path)

    calls = []

    def stub(system, user, schema, **kwargs):
        calls.append((system, user, schema, dict(kwargs)))
        return copy.deepcopy(REPLY)

    by_id = {s.source_id: s for s in sources}

    # is_conversation_source is true for b.vtt and c.zip and false for a.csv
    assert conversation_pipeline.is_conversation_source(by_id["sources/b.vtt"]) is True
    assert conversation_pipeline.is_conversation_source(by_id["sources/c.zip"]) is True
    assert conversation_pipeline.is_conversation_source(by_id["sources/a.csv"]) is False

    build = conversation_pipeline.build_conversations(sources, model="m", call=stub)

    # skipped is [["sources/c.zip", <a message containing "not a Slack export">]]
    skipped = [list(entry) for entry in field(build, "skipped")]
    assert len(skipped) == 1
    assert len(skipped[0]) == 2
    assert skipped[0][0] == "sources/c.zip"
    assert isinstance(skipped[0][1], str)
    assert "not a Slack export" in skipped[0][1]

    # the stub was called once (link_supersedes makes no call with fewer than two decisions)
    assert len(calls) == 1

    # the "fact" batch has one row whose message_id is "sources/b.vtt#1"
    fact_batches = [b for b in field(build, "batches") if field(b, "entity") == "fact"]
    assert len(fact_batches) == 1
    fact_batch = fact_batches[0]
    rows = list(field(fact_batch, "rows"))
    assert len(rows) == 1
    columns = list(field(fact_batch, "columns"))
    assert "message_id" in columns
    assert rows[0][columns.index("message_id")] == "sources/b.vtt#1"

    # the model's entity type names include "conversation", "message" and "action_item"
    model = field(build, "model")
    names = [field(entity_type, "name") for entity_type in field(model, "entity_types")]
    assert "conversation" in names
    assert "message" in names
    assert "action_item" in names