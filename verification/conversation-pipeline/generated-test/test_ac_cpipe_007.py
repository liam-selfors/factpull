# hotdocs-criterion: sha256:6749fdc6d7e5fb0ea76c55b75860ca607f0c2481930efff7decc86079860c7ca
"""AC-CPIPE-007: documents are read through document-reader, failing ones skipped,
and the layout-2 rendering leaves the counted location out of the prompt."""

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


def test_ac_cpipe_007_documents_read_skipped_and_modelled(tmp_path, monkeypatch):
    work = tmp_path / "work"
    (work / "sources").mkdir(parents=True)
    d_path = work / "sources" / "d.html"
    d_path.write_text("<title>Plan</title><p>Fred owns the plan.</p>", encoding="utf-8")
    e_path = work / "sources" / "e.pdf"
    e_path.write_bytes(b"not a pdf")
    f_path = work / "sources" / "f.docx"
    f_path.write_bytes(b"not a zip")
    g_path = work / "sources" / "g.txt"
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

    calls = []

    def stub(*args, **kwargs):
        calls.append((args, kwargs))
        return {"facts": [{"kind": "entity", "entity_type": "action_item",
                           "entity_name": "Prepare plan", "quote": "Fred owns the plan",
                           "confidence": 0.9}]}

    # A fresh working directory without gen/, so the default repo_root "."
    # resolves every dependency from the tool root.
    empty_root = tmp_path / "root"
    empty_root.mkdir()
    monkeypatch.chdir(empty_root)

    assert conversation_pipeline.is_conversation_source(d) is True
    assert conversation_pipeline.is_conversation_source(e) is True
    assert conversation_pipeline.is_conversation_source(f) is True
    assert conversation_pipeline.is_conversation_source(g) is False

    build = conversation_pipeline.build_conversations(sources, model="m", call=stub)

    skipped = [list(item) for item in field(build, "skipped")]
    assert len(skipped) == 2, skipped
    assert skipped[0][0] == "sources/e.pdf"
    assert isinstance(skipped[0][1], str) and "e.pdf" in skipped[0][1]
    assert skipped[1][0] == "sources/f.docx"
    assert isinstance(skipped[1][1], str) and "f.docx" in skipped[1][1]

    assert field(build, "sources") == 1
    assert field(build, "conversations") == 1
    assert field(build, "messages") == 1
    assert field(build, "facts") == 1

    assert len(calls) == 1, calls
    args, kwargs = calls[0]
    if len(args) >= 2:
        user = args[1]
    else:
        user = kwargs.get("user", kwargs.get("user_prompt"))
    assert isinstance(user, str)
    assert "\ndocument: Fred owns the plan." in user
    assert "paragraph 1" not in user

    batches = field(build, "batches")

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