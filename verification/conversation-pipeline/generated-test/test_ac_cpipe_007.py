# hotdocs-criterion: sha256:830c89078141b403024092b9e990d63dbf8bec22d66578c65fb7bb332c2a4538
import types

import conversation_pipeline


DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def batch_named(batches, name):
    found = [b for b in batches if field(b, "entity") == name]
    assert len(found) == 1, "expected exactly one batch named " + repr(name)
    return found[0]


def cell(batch, row, column):
    columns = list(field(batch, "columns"))
    return row[columns.index(column)]


def test_ac_cpipe_007(tmp_path, monkeypatch):
    src_dir = tmp_path / "sources"
    src_dir.mkdir()
    d_path = src_dir / "d.html"
    e_path = src_dir / "e.pdf"
    f_path = src_dir / "f.docx"
    g_path = src_dir / "g.txt"
    d_path.write_bytes(b"<title>Plan</title><p>Fred owns the plan.</p>")
    e_path.write_bytes(b"not a pdf")
    f_path.write_bytes(b"not a zip")
    g_path.write_bytes(b"Fred owns the plan.")

    d = types.SimpleNamespace(source_id="sources/d.html", path=str(d_path), media_type="text/html")
    e = types.SimpleNamespace(source_id="sources/e.pdf", path=str(e_path), media_type="application/pdf")
    f = types.SimpleNamespace(source_id="sources/f.docx", path=str(f_path), media_type=DOCX)
    g = types.SimpleNamespace(source_id="sources/g.txt", path=str(g_path), media_type="text/plain")
    sources = [d, e, f, g]

    calls = []

    def stub(*args, **kwargs):
        calls.append((args, kwargs))
        return {"facts": [{"kind": "entity", "entity_type": "action_item",
                           "entity_name": "Prepare plan", "quote": "Fred owns the plan",
                           "confidence": 0.9}]}

    # repo_root defaults to the current directory; a directory without gen/
    # makes every dependency come from the tool root.
    monkeypatch.chdir(tmp_path)

    assert conversation_pipeline.is_conversation_source(d) is True
    assert conversation_pipeline.is_conversation_source(e) is True
    assert conversation_pipeline.is_conversation_source(f) is True
    assert conversation_pipeline.is_conversation_source(g) is False

    result = conversation_pipeline.build_conversations(sources, model="m", call=stub)

    skipped = [list(entry) for entry in field(result, "skipped")]
    assert len(skipped) == 2
    assert all(len(entry) == 2 for entry in skipped)
    assert skipped[0][0] == "sources/e.pdf"
    assert isinstance(skipped[0][1], str) and "e.pdf" in skipped[0][1]
    assert skipped[1][0] == "sources/f.docx"
    assert isinstance(skipped[1][1], str) and "f.docx" in skipped[1][1]

    assert field(result, "sources") == 1
    assert field(result, "conversations") == 1
    assert field(result, "messages") == 1
    assert field(result, "facts") == 1

    assert len(calls) == 1
    args, kwargs = calls[0]
    texts = [a for a in args if isinstance(a, str)]
    texts += [v for v in kwargs.values() if isinstance(v, str)]
    user_prompt = args[1] if len(args) > 1 and isinstance(args[1], str) else None
    needle = "[paragraph 1] document: Fred owns the plan."
    if user_prompt is not None:
        assert needle in user_prompt
    else:
        assert any(needle in t for t in texts)

    batches = field(result, "batches")

    conversation = batch_named(batches, "conversation")
    rows = [list(r) for r in field(conversation, "rows")]
    assert len(rows) == 1
    assert cell(conversation, rows[0], "medium") == "document"
    assert cell(conversation, rows[0], "title") == "Plan"

    message = batch_named(batches, "message")
    rows = [list(r) for r in field(message, "rows")]
    assert len(rows) == 1
    assert cell(message, rows[0], "message_id") == "sources/d.html#1"
    assert cell(message, rows[0], "location") == "paragraph 1"

    fact = batch_named(batches, "fact")
    rows = [list(r) for r in field(fact, "rows")]
    assert len(rows) == 1
    assert cell(fact, rows[0], "message_id") == "sources/d.html#1"