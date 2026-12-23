# hotdocs-criterion: sha256:29417095ffc8c4543845236456d63af3d8ac6698e37de90936e8b0c35e3b6b97
import json
import types

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


REPLY = {
    "facts": [
        {"kind": "entity", "entity_type": "action_item", "entity_name": "Prepare plan",
         "quote": "Fred owns the plan", "confidence": 0.9},
        {"kind": "entity", "entity_type": "risk", "entity_name": "x",
         "quote": "not there", "confidence": 0.9},
    ]
}


def test_ac_cpipe_001(tmp_path, monkeypatch):
    work = tmp_path / "work"
    (work / "sources").mkdir(parents=True)
    vtt = work / "sources" / "b.vtt"
    vtt.write_text(
        "WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ada>Fred owns the plan.\n",
        encoding="utf-8",
    )
    csv = work / "sources" / "a.csv"
    csv.write_text("id,name\n1,Ada\n", encoding="utf-8")
    zf = work / "sources" / "c.zip"
    zf.write_bytes(b"this is not a zip file at all\n")

    # Run from a directory without gen/, so dependencies come from the tool root.
    monkeypatch.chdir(work)

    b = types.SimpleNamespace(source_id="sources/b.vtt", path=str(vtt), media_type="text/vtt")
    a = types.SimpleNamespace(source_id="sources/a.csv", path=str(csv), media_type="text/csv")
    c = types.SimpleNamespace(source_id="sources/c.zip", path=str(zf), media_type="application/zip")
    sources = [b, a, c]

    log_path = tmp_path / "calls.log"

    def stub(system, user, schema, *, model=None, cache_dir=None, **kwargs):
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"model": model, "user": user}) + "\n")
        return json.loads(json.dumps(REPLY))

    assert conversation_pipeline.is_conversation_source(b) is True
    assert conversation_pipeline.is_conversation_source(c) is True
    assert conversation_pipeline.is_conversation_source(a) is False

    result = conversation_pipeline.build_conversations(sources, model="m", call=stub)

    skipped = [list(entry) for entry in field(result, "skipped")]
    assert len(skipped) == 1
    assert skipped[0][0] == "sources/c.zip"
    assert "not a Slack export" in skipped[0][1]

    lines = [ln for ln in log_path.read_text(encoding="utf-8").splitlines() if ln.strip()] \
        if log_path.exists() else []
    assert len(lines) == 1

    batches = field(result, "batches")
    fact_batches = [bt for bt in batches if field(bt, "entity") == "fact"]
    assert len(fact_batches) == 1
    fact_batch = fact_batches[0]
    rows = list(field(fact_batch, "rows"))
    assert len(rows) == 1
    columns = list(field(fact_batch, "columns"))
    assert rows[0][columns.index("message_id")] == "sources/b.vtt#1"

    model = field(result, "model")
    names = [field(et, "name") for et in field(model, "entity_types")]
    assert "conversation" in names
    assert "message" in names
    assert "action_item" in names