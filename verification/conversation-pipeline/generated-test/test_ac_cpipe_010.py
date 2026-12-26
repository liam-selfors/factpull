# hotdocs-criterion: sha256:2228c6048a2866683555499b85395e1424182c3f94830f0e93b8cc910b29b042
import hashlib
import os
import types

import conversation_pipeline


QUOTE = "Fred owns the launch plan"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _write_mbox(path):
    parts = []
    for n in range(1, 14):
        body = "Fred owns the launch plan." if n == 12 else "Note " + str(n) + "."
        parts.append(
            "From ada@x Mon Jan  1 00:00:00 2024\n"
            + "From: ada@x\n"
            + "To: bo@x\n"
            + "Subject: Topic " + str(n) + "\n"
            + "Message-ID: <m" + str(n) + "@x>\n"
            + "Date: Mon, 01 Jan 2024 00:" + str(n).zfill(2) + ":00 +0000\n"
            + "\n"
            + body + "\n"
            + "\n"
        )
    data = "".join(parts).encode("utf-8")
    with open(path, "wb") as f:
        f.write(data)
    return data


def test_ac_cpipe_010(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    sources_dir = tmp_path / "sources"
    sources_dir.mkdir()
    mbox_path = sources_dir / "t.mbox"
    data = _write_mbox(str(mbox_path))
    ledger_dir = tmp_path / "l"
    ledger_dir.mkdir()

    prompts = []

    def stub(system, user, schema, **kwargs):
        prompts.append((str(system), str(user)))
        required = list((schema or {}).get("required", []))
        if QUOTE in str(user) and required == ["facts"]:
            return {"facts": [{"kind": "entity", "entity_type": "action_item",
                               "entity_name": "Launch plan", "quote": QUOTE,
                               "confidence": 0.9}]}
        return {name: [] for name in required}

    source = types.SimpleNamespace(
        source_id="sources/t.mbox",
        path=str(mbox_path),
        media_type="application/mbox",
        content_hash=hashlib.sha256(data).hexdigest(),
    )

    result = conversation_pipeline.build_conversations(
        [source], model="m", call=stub, ledger_dir=str(ledger_dir))

    # The extraction prompt holding the quote was actually sent.
    assert any(QUOTE in user for _, user in prompts)

    # No prompt contains "message 12".
    for system, user in prompts:
        assert "message 12" not in system
        assert "message 12" not in user

    batches = list(field(result, "batches"))

    found = False
    for batch in batches:
        for row in list(field(batch, "provenance")):
            if field(row, "quote") == QUOTE and field(row, "location") == "message 12":
                found = True
    assert found, "no ProvenanceRow with the quote at location 'message 12'"

    fact_batches = [b for b in batches if field(b, "entity") == "fact"]
    assert fact_batches, "no fact batch"
    message_ids = []
    for b in fact_batches:
        columns = list(field(b, "columns"))
        qi = columns.index("quote")
        mi = columns.index("message_id")
        for r in field(b, "rows"):
            if r[qi] == QUOTE:
                message_ids.append(r[mi])
    assert message_ids, "no fact row with the quote"
    assert all(m == "<m12@x>" for m in message_ids)