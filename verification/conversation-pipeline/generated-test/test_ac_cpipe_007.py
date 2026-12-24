# hotdocs-criterion: sha256:9368e518a775bf1859c129d90431973683dad6ba6d535fbe5dec0201c31431e4
import json
import types

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _batch(batches, entity):
    found = [b for b in batches if field(b, "entity") == entity]
    assert len(found) == 1, entity
    return found[0]


def _cell(batch, row, column):
    columns = list(field(batch, "columns"))
    return list(row)[columns.index(column)]


def test_ac_cpipe_007(tmp_path):
    src_dir = tmp_path / "sources"
    src_dir.mkdir()
    d_path = src_dir / "d.html"
    d_path.write_text("<title>Plan</title><p>Fred owns the plan.</p>", encoding="utf-8")
    e_path = src_dir / "e.pdf"
    e_path.write_bytes(b"not a pdf")
    f_path = src_dir / "f.docx"
    f_path.write_bytes(b"not a zip")
    g_path = src_dir / "g.txt"
    g_path.write_text("Fred owns the plan.", encoding="utf-8")

    d = types.SimpleNamespace(source_id="sources/d.html", path=str(d_path), media_type="text/html")
    e = types.SimpleNamespace(source_id="sources/e.pdf", path=str(e_path), media_type="application/pdf")
    f = types.SimpleNamespace(
        source_id="sources/f.docx",
        path=str(f_path),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )
    g = types.SimpleNamespace(source_id="sources/g.txt", path=str(g_path), media_type="text/plain")
    sources = [d, e, f, g]

    log_path = tmp_path / "calls.log"

    def stub(system, user, schema, model=None, cache_dir=None, **kwargs):
        with open(str(log_path), "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"user": user, "model": model}) + "\n")
        return {"facts": [{"kind": "entity", "entity_type": "action_item",
                           "entity_name": "Prepare plan", "quote": "Fred owns the plan",
                           "confidence": 0.9}]}

    assert conversation_pipeline.is_conversation_source(d) is True
    assert conversation_pipeline.is_conversation_source(e) is True
    assert conversation_pipeline.is_conversation_source(f) is True
    assert conversation_pipeline.is_conversation_source(g) is False

    result = conversation_pipeline.build_conversations(sources, model="m", call=stub)

    skipped = [list(x) for x in field(result, "skipped")]
    assert len(skipped) == 2
    assert len(skipped[0]) == 2 and len(skipped[1]) == 2
    assert skipped[0][0] == "sources/e.pdf"
    assert isinstance(skipped[0][1], str) and "e.pdf" in skipped[0][1]
    assert skipped[1][0] == "sources/f.docx"
    assert isinstance(skipped[1][1], str) and "f.docx" in skipped[1][1]

    assert field(result, "sources") == 1
    assert field(result, "conversations") == 1
    assert field(result, "messages") == 1
    assert field(result, "facts") == 1

    lines = [ln for ln in log_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(lines) == 1
    user = json.loads(lines[0])["user"]
    assert "\ndocument: Fred owns the plan." in user
    assert "paragraph 1" not in user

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