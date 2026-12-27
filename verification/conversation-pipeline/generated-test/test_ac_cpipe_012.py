# hotdocs-criterion: sha256:0cb370cd69b8046bc5584fcb8d9e026f7e0118fb5c843f736dc97ecf48e4b808
import re
import types

import conversation_pipeline


CLAIM_KEY = "attribute|project|project alpha|cost"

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

PATTERN = re.compile(r"Project Alpha costs (\d+) dollars")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def stub(system, user, schema, **kwargs):
    required = list(schema.get("required", [])) if isinstance(schema, dict) else []
    if "facts" in required:
        facts = []
        for m in PATTERN.finditer(user):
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


def make_source(tmp_path, text):
    sources = tmp_path / "sources"
    sources.mkdir(parents=True, exist_ok=True)
    path = sources / "box.mbox"
    path.write_bytes(text.encode("utf-8"))
    return types.SimpleNamespace(
        source_id="sources/box.mbox",
        path=str(path),
        media_type="application/mbox",
        content_hash="h",
    )


def batch_named(batches, name):
    for b in batches:
        if field(b, "entity") == name:
            return b
    raise AssertionError("no batch " + repr(name) + " in " + repr([field(b, "entity") for b in batches]))


def rows_as_dicts(batch):
    columns = list(field(batch, "columns"))
    return [dict(zip(columns, row)) for row in field(batch, "rows")]


def claim_row(ledger):
    batch = batch_named(field(ledger, "batches"), "claim")
    for row in field(batch, "rows"):
        if CLAIM_KEY in list(row):
            return dict(zip(list(field(batch, "columns")), row))
    raise AssertionError("no claim row for " + repr(CLAIM_KEY))


def build(tmp_path, text, led_name):
    source = make_source(tmp_path, text)
    d = tmp_path / "d"
    d.mkdir(exist_ok=True)
    return conversation_pipeline.build_conversations(
        [source],
        model="m",
        call=stub,
        passes=1,
        ledger_dir=str(d / led_name),
        now="2026-12-20T11:00:00Z",
    )


def test_same_sender_newest_statement_is_current_and_superseded(tmp_path):
    result = build(tmp_path, MARCH + JANUARY_ADA, "led")
    ledger = field(result, "ledger")
    assert ledger is not None

    row = claim_row(ledger)
    assert row["current_value"] == "2000"

    assert field(ledger, "open") == 0

    disc = rows_as_dicts(batch_named(field(ledger, "batches"), "discrepancy"))
    assert len(disc) == 1
    assert disc[0]["kind"] == "superseded"
    assert disc[0]["suggested_check"] == (
        "Ada gave 2000 on 2024-03-04, after 1000 on 2024-01-15. "
        "Confirm the earlier value no longer holds."
    )


def test_different_sender_later_value_is_open_conflict(tmp_path):
    result = build(tmp_path, MARCH + JANUARY_BO, "led2")
    ledger = field(result, "ledger")
    assert ledger is not None

    row = claim_row(ledger)
    assert row["current_value"] == "2000"

    assert field(ledger, "open") == 1

    disc = rows_as_dicts(batch_named(field(ledger, "batches"), "discrepancy"))
    assert len(disc) == 1
    assert disc[0]["kind"] == "value_conflict"
    assert str(disc[0]["suggested_check"]).startswith(
        "Different speakers give different values: 2000"
    )