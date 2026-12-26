# hotdocs-criterion: sha256:009ec385cf0f7f12d4007bd193e8e091d76dda5547d672a808019ac1d9a87007
import json
import types

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _batch(batches, entity):
    found = [b for b in batches if field(b, "entity") == entity]
    assert len(found) == 1, entity
    return found[0]


def _rows_as_dicts(batch):
    columns = list(field(batch, "columns"))
    return [dict(zip(columns, list(row))) for row in field(batch, "rows")]


def test_ac_cpipe_007_document_sources_read_and_failing_ones_skipped(tmp_path):
    src_dir = tmp_path / "sources"
    src_dir.mkdir()
    (src_dir / "d.html").write_bytes(
        "<title>Plan</title><p>Fred owns the plan.</p>".encode("utf-8"))
    (src_dir / "e.pdf").write_bytes(b"not a pdf")
    (src_dir / "f.docx").write_bytes(b"not a zip")
    (src_dir / "g.txt").write_bytes("Fred owns the plan.".encode("utf-8"))

    docx_type = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    d = types.SimpleNamespace(source_id="sources/d.html", path=str(src_dir / "d.html"),
                              media_type="text/html")
    e = types.SimpleNamespace(source_id="sources/e.pdf", path=str(src_dir / "e.pdf"),
                              media_type="application/pdf")
    f = types.SimpleNamespace(source_id="sources/f.docx", path=str(src_dir / "f.docx"),
                              media_type=docx_type)
    g = types.SimpleNamespace(source_id="sources/g.txt", path=str(src_dir / "g.txt"),
                              media_type="text/plain")
    sources = [d, e, f, g]

    log_path = tmp_path / "calls.jsonl"

    def stub(system, user, schema, *, model=None, cache_dir=None):
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"system": system, "user": user, "model": model,
                                 "cache_dir": cache_dir}) + "\n")
        return {"facts": [{"kind": "entity", "entity_type": "action_item",
                           "entity_name": "Prepare plan", "quote": "Fred owns the plan",
                           "confidence": 0.9}]}

    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    assert conversation_pipeline.is_conversation_source(d) is True
    assert conversation_pipeline.is_conversation_source(e) is True
    assert conversation_pipeline.is_conversation_source(f) is True
    assert conversation_pipeline.is_conversation_source(g) is False

    build = conversation_pipeline.build_conversations(
        sources, model="m", call=stub, repo_root=str(repo_root))

    skipped = [list(item) for item in field(build, "skipped")]
    assert len(skipped) == 2
    assert skipped[0][0] == "sources/e.pdf"
    assert "e.pdf" in skipped[0][1]
    assert skipped[1][0] == "sources/f.docx"
    assert "f.docx" in skipped[1][1]

    assert field(build, "sources") == 1
    assert field(build, "conversations") == 1
    assert field(build, "messages") == 1
    assert field(build, "facts") == 1

    lines = [ln for ln in log_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(lines) == 1
    user_prompt = json.loads(lines[0])["user"]
    assert "\ndocument: Fred owns the plan." in user_prompt
    assert "paragraph 1" not in user_prompt

    batches = field(build, "batches")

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