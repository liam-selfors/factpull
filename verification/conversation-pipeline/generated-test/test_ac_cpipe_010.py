# hotdocs-criterion: sha256:8b3f0dda13f90e6e98b0c03d8059ff0350f8f48301ca12585dd32bc4e54082b2
import copy
import hashlib
import os
import types

import conversation_pipeline


QUOTE = "Fred owns the launch plan"
FACT_REPLY = {
    "facts": [
        {
            "kind": "entity",
            "entity_type": "action_item",
            "entity_name": "Launch plan",
            "quote": "Fred owns the launch plan",
            "confidence": 0.9,
        }
    ]
}


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _mbox_text():
    parts = []
    for n in range(1, 14):
        body = "Fred owns the launch plan." if n == 12 else "Note " + str(n) + "."
        minute = str(n).zfill(2)
        parts.append(
            "From ada@x Mon Jan  1 09:" + minute + ":00 2024\n"
            + "From: ada@x\n"
            + "To: team@x\n"
            + "Subject: Plan\n"
            + "Date: Mon, 01 Jan 2024 09:" + minute + ":00 +0000\n"
            + "Message-ID: <m" + str(n) + "@x>\n"
            + "\n"
            + body + "\n"
            + "\n"
        )
    return "".join(parts)


def _make_stub(prompts, calls):
    def stub(*args, **kwargs):
        values = list(args) + list(kwargs.values())
        texts = [v for v in values if isinstance(v, str)]
        schema = None
        if len(args) >= 3 and isinstance(args[2], dict):
            schema = args[2]
        elif isinstance(kwargs.get("schema"), dict):
            schema = kwargs["schema"]
        else:
            for v in values:
                if isinstance(v, dict) and "properties" in v:
                    schema = v
                    break
        # model and cache_dir are not prompts
        prompt_texts = [t for t in texts if t not in (kwargs.get("model"), kwargs.get("cache_dir"))]
        prompts.extend(prompt_texts)
        calls.append(1)
        required = list((schema or {}).get("required", []))
        if required == ["facts"] and any(QUOTE in t for t in prompt_texts):
            return copy.deepcopy(FACT_REPLY)
        return {name: [] for name in required}

    return stub


def test_ac_cpipe_010_reader_locations_not_sent_but_kept(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "sources").mkdir()
    mbox_path = tmp_path / "sources" / "t.mbox"
    data = _mbox_text().encode("utf-8")
    mbox_path.write_bytes(data)
    ledger = tmp_path / "l"
    ledger.mkdir()

    source = types.SimpleNamespace(
        source_id="sources/t.mbox",
        path=str(mbox_path),
        media_type="application/mbox",
        content_hash=hashlib.sha256(data).hexdigest(),
        kind="text",
        meta={},
    )

    prompts = []
    calls = []
    stub = _make_stub(prompts, calls)

    result = conversation_pipeline.build_conversations(
        [source], model="m", call=stub, ledger_dir=str(ledger)
    )

    assert calls, "the stub call was never used"
    assert any(QUOTE in p for p in prompts), "message 12's text was never sent to the model"

    # Then no prompt contains "message 12"
    for p in prompts:
        assert "message 12" not in p, p

    batches = list(field(result, "batches"))

    # And a ProvenanceRow with the quote and the reader's own location
    prov_rows = []
    for batch in batches:
        prov = field(batch, "provenance")
        if prov is None:
            continue
        prov_rows.extend(list(prov))
    matching = [
        r for r in prov_rows
        if field(r, "quote") == "Fred owns the launch plan" and field(r, "location") == "message 12"
    ]
    assert matching, [
        (field(r, "quote"), field(r, "location")) for r in prov_rows
    ]

    # And the fact's message_id is that of message 12 as email-reader gives it
    expected_id = "<m12@x>"
    found_ids = []
    for batch in batches:
        if field(batch, "entity") != "fact":
            continue
        columns = list(field(batch, "columns"))
        if "quote" not in columns or "message_id" not in columns:
            continue
        qi = columns.index("quote")
        mi = columns.index("message_id")
        for row in field(batch, "rows"):
            if row[qi] == "Fred owns the launch plan":
                found_ids.append(row[mi])
    assert found_ids, "no fact row with the quote"
    assert all(mid == expected_id for mid in found_ids), found_ids