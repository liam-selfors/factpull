# hotdocs-criterion: sha256:12361d46f541c6e3c71c85a81b3910381e1d82c24e2521ebb837051ff0e63959
import types

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def batch_named(batches, name):
    found = [b for b in batches if field(b, "entity") == name]
    assert len(found) == 1, name
    return found[0]


def cell(batch, row, column):
    columns = list(field(batch, "columns"))
    return row[columns.index(column)]


def test_ac_cpipe_007(tmp_path):
    src = tmp_path / "sources"
    src.mkdir()
    d = src / "d.html"
    d.write_text("<title>Plan</title><p>Fred owns the plan.</p>", encoding="utf-8")
    e = src / "e.pdf"
    e.write_bytes(b"not a pdf")
    f = src / "f.docx"
    f.write_bytes(b"not a zip")
    g = src / "g.txt"
    g.write_text("Fred owns the plan.", encoding="utf-8")

    sd = types.SimpleNamespace(source_id="sources/d.html", path=str(d), media_type="text/html")
    se = types.SimpleNamespace(source_id="sources/e.pdf", path=str(e), media_type="application/pdf")
    sf = types.SimpleNamespace(
        source_id="sources/f.docx",
        path=str(f),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )
    sg = types.SimpleNamespace(source_id="sources/g.txt", path=str(g), media_type="text/plain")
    sources = [sd, se, sf, sg]

    calls = []

    def stub(system, user, schema, **kwargs):
        calls.append({"system": system, "user": user, "schema": schema, "kwargs": kwargs})
        return {
            "facts": [
                {
                    "kind": "entity",
                    "entity_type": "action_item",
                    "entity_name": "Prepare plan",
                    "quote": "Fred owns the plan",
                    "confidence": 0.9,
                }
            ]
        }

    assert conversation_pipeline.is_conversation_source(sd) is True
    assert conversation_pipeline.is_conversation_source(se) is True
    assert conversation_pipeline.is_conversation_source(sf) is True
    assert conversation_pipeline.is_conversation_source(sg) is False

    build = conversation_pipeline.build_conversations(sources, model="m", call=stub)

    skipped = [list(x) for x in field(build, "skipped")]
    assert len(skipped) == 2
    assert skipped[0][0] == "sources/e.pdf"
    assert "e.pdf" in skipped[0][1]
    assert skipped[1][0] == "sources/f.docx"
    assert "f.docx" in skipped[1][1]

    assert field(build, "sources") == 1
    assert field(build, "conversations") == 1
    assert field(build, "messages") == 1
    assert field(build, "facts") == 1

    assert len(calls) == 1
    user = calls[0]["user"]
    assert "\ndocument: Fred owns the plan." in user
    assert "paragraph 1" not in user

    batches = list(field(build, "batches"))

    conv = batch_named(batches, "conversation")
    conv_rows = list(field(conv, "rows"))
    assert len(conv_rows) == 1
    assert cell(conv, conv_rows[0], "medium") == "document"
    assert cell(conv, conv_rows[0], "title") == "Plan"

    msg = batch_named(batches, "message")
    msg_rows = list(field(msg, "rows"))
    assert len(msg_rows) == 1
    assert cell(msg, msg_rows[0], "message_id") == "sources/d.html#1"
    assert cell(msg, msg_rows[0], "location") == "paragraph 1"

    fact = batch_named(batches, "fact")
    fact_rows = list(field(fact, "rows"))
    assert len(fact_rows) == 1
    assert cell(fact, fact_rows[0], "message_id") == "sources/d.html#1"