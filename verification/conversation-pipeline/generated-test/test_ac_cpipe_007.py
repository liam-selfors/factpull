# hotdocs-criterion: sha256:9368e518a775bf1859c129d90431973683dad6ba6d535fbe5dec0201c31431e4
import types

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _batch(batches, entity):
    found = [b for b in batches if field(b, "entity") == entity]
    assert len(found) == 1, entity
    return found[0]


def _rows_as_dicts(batch):
    columns = list(field(batch, "columns"))
    return [dict(zip(columns, list(row))) for row in field(batch, "rows")]


def test_ac_cpipe_007_documents_read_failing_skipped(tmp_path):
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
    f = types.SimpleNamespace(source_id="sources/f.docx", path=str(f_path), media_type=DOCX)
    g = types.SimpleNamespace(source_id="sources/g.txt", path=str(g_path), media_type="text/plain")
    sources = [d, e, f, g]

    calls = []

    def stub(system, user, schema, **kwargs):
        calls.append({"system": system, "user": user, "schema": schema, "kwargs": kwargs})
        return {"facts": [{"kind": "entity", "entity_type": "action_item",
                           "entity_name": "Prepare plan", "quote": "Fred owns the plan",
                           "confidence": 0.9}]}

    assert conversation_pipeline.is_conversation_source(d) is True
    assert conversation_pipeline.is_conversation_source(e) is True
    assert conversation_pipeline.is_conversation_source(f) is True
    assert conversation_pipeline.is_conversation_source(g) is False

    result = conversation_pipeline.build_conversations(sources, model="m", call=stub)

    skipped = [list(entry) for entry in field(result, "skipped")]
    assert len(skipped) == 2
    assert skipped[0][0] == "sources/e.pdf"
    assert "e.pdf" in skipped[0][1]
    assert skipped[1][0] == "sources/f.docx"
    assert "f.docx" in skipped[1][1]

    assert field(result, "sources") == 1
    assert field(result, "conversations") == 1
    assert field(result, "messages") == 1
    assert field(result, "facts") == 1

    assert len(calls) == 1
    user_prompt = calls[0]["user"]
    assert "\ndocument: Fred owns the plan." in user_prompt
    assert "paragraph 1" not in user_prompt

    batches = list(field(result, "batches"))

    conv_rows = _rows_as_dicts(_batch(batches, "conversation"))
    assert len(conv_rows) == 1
    assert conv_rows[0]["medium"] == "document"
    assert conv_rows[0]["title"] == "Plan"

    msg_rows = _rows_as_dicts(_batch(batches, "message"))
    assert len(msg_rows) == 1
    assert msg_rows[0]["message_id"] == "sources/d.html#1"
    assert msg_rows[0]["location"] == "paragraph 1"

    fact_rows = _rows_as_dicts(_batch(batches, "fact"))
    assert len(fact_rows) == 1
    assert fact_rows[0]["message_id"] == "sources/d.html#1"