# hotdocs-criterion: sha256:0152cfd3b715d06364c55fd67b8a5c44a3a2d71f525a34335de0d58607f0f7d5
import re
import types

import conversation_pipeline


KEY = "attribute|project|project alpha|cost"

MARCH = (
    "From a@x.org Mon Mar  4 10:00:00 2024\n"
    "From: Ada <a@x.org>\n"
    "To: Bo <b@x.org>\n"
    "Subject: Alpha\n"
    "Message-ID: <m@x.org>\n"
    "Date: Mon, 4 Mar 2024 10:00:00 +0000\n"
    "\n"
    "Project Alpha costs 2000 dollars.\n"
    "\n"
)

JANUARY_ADA = (
    "From a@x.org Mon Jan 15 09:00:00 2024\n"
    "From: Ada <a@x.org>\n"
    "To: Bo <b@x.org>\n"
    "Subject: Alpha budget\n"
    "Message-ID: <j@x.org>\n"
    "Date: Mon, 15 Jan 2024 09:00:00 +0000\n"
    "\n"
    "Project Alpha costs 1000 dollars.\n"
)

JANUARY_BO = (
    "From b@x.org Mon Jan 15 09:00:00 2024\n"
    "From: Bo <b@x.org>\n"
    "To: Ada <a@x.org>\n"
    "Subject: Alpha budget\n"
    "Message-ID: <j@x.org>\n"
    "Date: Mon, 15 Jan 2024 09:00:00 +0000\n"
    "\n"
    "Project Alpha costs 1000 dollars.\n"
)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def stub(system, user, schema, **kwargs):
    required = list(schema.get("required", [])) if isinstance(schema, dict) else []
    if "facts" in required:
        facts = []
        for m in re.finditer(r"Project Alpha costs (\d+) dollars", str(user)):
            facts.append({
                "kind": "attribute",
                "entity_type": "project",
                "entity_name": "Project Alpha",
                "attribute": "cost",
                "value": int(m.group(1)),
                "value_type": "integer",
                "quote": m.group(0),
                "confidence": 0.9,
            })
        return {"facts": facts}
    return {k: [] for k in required}


def make_source(tmp_path, text):
    path = tmp_path / "box.mbox"
    path.write_bytes(text.encode("utf-8"))
    return types.SimpleNamespace(
        source_id="sources/box.mbox",
        path=str(path),
        media_type="application/mbox",
        content_hash="h",
    )


def batch_named(ledger, name):
    for b in field(ledger, "batches"):
        if field(b, "entity") == name:
            return b
    raise AssertionError("no batch " + repr(name))


def rows_as_dicts(batch):
    cols = list(field(batch, "columns"))
    return [dict(zip(cols, list(r))) for r in field(batch, "rows")]


def claim_row(ledger):
    rows = rows_as_dicts(batch_named(ledger, "claim"))
    matching = [r for r in rows if r.get("claim_key") == KEY]
    if not matching:
        matching = [r for r in rows if KEY in r.values()]
    assert len(matching) == 1, rows
    return matching[0]


def run(tmp_path, text, led_name):
    d = tmp_path / "d"
    d.mkdir(exist_ok=True)
    source = make_source(tmp_path, text)
    result = conversation_pipeline.build_conversations(
        [source],
        model="m",
        call=stub,
        passes=1,
        ledger_dir=str(d / led_name),
        now="2026-12-20T11:00:00Z",
    )
    ledger = field(result, "ledger")
    assert ledger is not None
    return ledger


def test_same_sender_later_value_supersedes_whatever_file_order(tmp_path):
    ledger = run(tmp_path, MARCH + JANUARY_ADA, "led")
    assert claim_row(ledger)["current_value"] == "2000"
    assert field(ledger, "open") == 0
    rows = rows_as_dicts(batch_named(ledger, "discrepancy"))
    assert len(rows) == 1, rows
    assert rows[0]["kind"] == "superseded"
    assert rows[0]["suggested_check"] == (
        "Ada gave 2000 on 2024-03-04, after 1000 on 2024-01-15. "
        "Confirm the earlier value no longer holds."
    )


def test_different_sender_later_value_stays_open_conflict(tmp_path):
    ledger = run(tmp_path, MARCH + JANUARY_BO, "led2")
    assert claim_row(ledger)["current_value"] == "2000"
    assert field(ledger, "open") == 1
    rows = rows_as_dicts(batch_named(ledger, "discrepancy"))
    assert len(rows) == 1, rows
    assert rows[0]["kind"] == "value_conflict"
    assert str(rows[0]["suggested_check"]).startswith(
        "Different speakers give different values: 2000"
    )