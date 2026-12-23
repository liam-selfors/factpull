# hotdocs-criterion: sha256:9548308f6f3b18c2b908d9f5a99128bfe31b88bce329f78b5933fbf8c2c472f7
import types

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _batch(batches, entity):
    found = [b for b in batches if field(b, "entity") == entity]
    assert len(found) == 1, "expected one " + repr(entity) + " batch, got " + repr(len(found))
    return found[0]


def _cell(batch, row, column):
    columns = list(field(batch, "columns"))
    return row[columns.index(column)]


def test_ac_cpipe_007(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    src = tmp_path / "sources"
    src.mkdir()
    (src / "d.html").write_text("<title>Plan</title><p>Fred owns the plan.</p>", encoding="utf-8")
    (src / "e.pdf").write_bytes(b"not a pdf")
    (src / "f.docx").write_bytes(b"not a zip")
    (src / "g.txt").write_text("Fred owns the plan.", encoding="utf-8")

    d = types.SimpleNamespace(source_id="sources/d.html", path=str(src / "d.html"),
                              media_type="text/html")
    e = types.SimpleNamespace(source_id="sources/e.pdf", path=str(src / "e.pdf"),
                              media_type="application/pdf")
    f = types.SimpleNamespace(
        source_id="sources/f.docx", path=str(src / "f.docx"),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    g = types.SimpleNamespace(source_id="sources/g.txt", path=str(src / "g.txt"),
                              media_type="text/plain")
    sources = [d, e, f, g]

    calls = []

    def stub(system, user, schema, model=None, cache_dir=None, **kwargs):
        calls.append({"system": system, "user": user, "schema": schema,
                      "model": model, "cache_dir": cache_dir})
        return {"facts": [{"kind": "entity", "entity_type": "action_item",
                           "entity_name": "Prepare plan", "quote": "Fred owns the plan",
                           "confidence": 0.9}]}

    assert conversation_pipeline.is_conversation_source(d) is True
    assert conversation_pipeline.is_conversation_source(e) is True
    assert conversation_pipeline.is_conversation_source(f) is True
    assert conversation_pipeline.is_conversation_source(g) is False

    result = conversation_pipeline.build_conversations(sources, model="m", call=stub)

    skipped = [list(item) for item in field(result, "skipped")]
    assert len(skipped) == 2, skipped
    assert skipped[0][0] == "sources/e.pdf"
    assert isinstance(skipped[0][1], str) and "e.pdf" in skipped[0][1]
    assert skipped[1][0] == "sources/f.docx"
    assert isinstance(skipped[1][1], str) and "f.docx" in skipped[1][1]

    assert field(result, "sources") == 1
    assert field(result, "conversations") == 1
    assert field(result, "messages") == 1
    assert field(result, "facts") == 1

    assert len(calls) == 1, calls
    user = calls[0]["user"]
    assert "\ndocument: Fred owns the plan." in user, user
    assert "paragraph 1" not in user, user

    batches = list(field(result, "batches"))

    conv = _batch(batches, "conversation")
    conv_rows = list(field(conv, "rows"))
    assert len(conv_rows) == 1
    assert _cell(conv, conv_rows[0], "medium") == "document"
    assert _cell(conv, conv_rows[0], "title") == "Plan"

    msg = _batch(batches, "message")
    msg_rows = list(field(msg, "rows"))
    assert len(msg_rows) == 1
    assert _cell(msg, msg_rows[0], "message_id") == "sources/d.html#1"
    assert _cell(msg, msg_rows[0], "location") == "paragraph 1"

    fact = _batch(batches, "fact")
    fact_rows = list(field(fact, "rows"))
    assert len(fact_rows) == 1
    assert _cell(fact, fact_rows[0], "message_id") == "sources/d.html#1"