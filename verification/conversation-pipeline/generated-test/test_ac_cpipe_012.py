# hotdocs-criterion: sha256:81dccab192046b5b24e02a1655ddfb296b7ec4e2bd0d6f99938ad1a8693a69ce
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

JAN_ADA = (
    "From a@x.org Mon Jan 15 09:00:00 2024\n"
    "From: Ada <a@x.org>\n"
    "To: Bo <b@x.org>\n"
    "Subject: Alpha budget\n"
    "Message-ID: <j@x.org>\n"
    "Date: Mon, 15 Jan 2024 09:00:00 +0000\n"
    "\n"
    "Project Alpha costs 1000 dollars.\n"
)

JAN_BO = (
    "From b@x.org Mon Jan 15 09:00:00 2024\n"
    "From: Bo <b@x.org>\n"
    "To: Ada <a@x.org>\n"
    "Subject: Alpha budget\n"
    "Message-ID: <j@x.org>\n"
    "Date: Mon, 15 Jan 2024 09:00:00 +0000\n"
    "\n"
    "Project Alpha costs 1000 dollars.\n"
)

PATTERN = re.compile(r"Project Alpha costs (\d+) dollars")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def stub(system, user, schema, *args, **kwargs):
    required = list(schema.get("required", [])) if isinstance(schema, dict) else []
    if "facts" in required:
        facts = []
        for m in PATTERN.finditer(user or ""):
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
    return {key: [] for key in required}


def batch_named(batches, name):
    found = [b for b in batches if field(b, "entity") == name]
    assert len(found) == 1, "expected one " + repr(name) + " batch, got " + repr(len(found))
    return found[0]


def rows_as_dicts(batch):
    columns = list(field(batch, "columns"))
    return [dict(zip(columns, row)) for row in field(batch, "rows")]


def run(tmp_path, name, text):
    src_dir = tmp_path / ("src-" + name)
    src_dir.mkdir()
    mbox = src_dir / "box.mbox"
    mbox.write_bytes(text.encode("utf-8"))
    d = tmp_path / ("d-" + name)
    d.mkdir()
    source = types.SimpleNamespace(
        source_id="sources/box.mbox",
        path=str(mbox),
        media_type="application/mbox",
        content_hash="h",
    )
    result = conversation_pipeline.build_conversations(
        [source], model="m", call=stub, passes=1,
        ledger_dir=str(d / "led"), now="2026-12-20T11:00:00Z",
    )
    ledger = field(result, "ledger")
    assert ledger is not None
    batches = list(field(ledger, "batches"))
    claims = rows_as_dicts(batch_named(batches, "claim"))
    claim_rows = [r for r in claims if KEY in [v for v in r.values()]]
    assert len(claim_rows) == 1, repr(claims)
    discrepancies = rows_as_dicts(batch_named(batches, "discrepancy"))
    return ledger, claim_rows[0], discrepancies


def test_newest_statement_is_current_and_same_sender_supersedes(tmp_path):
    ledger, claim, discrepancies = run(tmp_path, "ada", MARCH + JAN_ADA)
    assert claim["current_value"] == "2000"
    assert field(ledger, "open") == 0
    assert len(discrepancies) == 1, repr(discrepancies)
    assert discrepancies[0]["kind"] == "superseded"
    assert discrepancies[0]["suggested_check"] == (
        "Ada gave 2000 on 2024-03-04, after 1000 on 2024-01-15. "
        "Confirm the earlier value no longer holds."
    )


def test_different_sender_later_value_stays_open_conflict(tmp_path):
    ledger, claim, discrepancies = run(tmp_path, "bo", MARCH + JAN_BO)
    assert claim["current_value"] == "2000"
    assert field(ledger, "open") == 1
    assert len(discrepancies) == 1, repr(discrepancies)
    assert discrepancies[0]["kind"] == "value_conflict"
    assert str(discrepancies[0]["suggested_check"]).startswith(
        "Different speakers give different values: 2000"
    )