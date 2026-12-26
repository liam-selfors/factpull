# hotdocs-criterion: sha256:b9d9e8a4522912739c782067aa9bd025cd6f5b23695b6daa8030a34d653e7024
import re
import types

import conversation_pipeline


CLAIM_KEY = "attribute|project|project alpha|cost"
PATTERN = re.compile(r"Project Alpha costs (\d+) dollars")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def stub(*args, **kwargs):
    names = ["system", "prompt", "schema"]
    vals = {}
    for i, n in enumerate(names):
        if i < len(args):
            vals[n] = args[i]
        elif n in kwargs:
            vals[n] = kwargs[n]
        else:
            vals[n] = None
    prompt = vals["prompt"] or ""
    if not isinstance(prompt, str):
        prompt = str(prompt)
    schema = vals["schema"] or {}
    required = list(schema.get("required", [])) if isinstance(schema, dict) else []
    if "facts" in required:
        facts = []
        for m in PATTERN.finditer(prompt):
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


def make_source(tmp_path, sub, text):
    src_dir = tmp_path / sub / "sources"
    src_dir.mkdir(parents=True)
    path = src_dir / "box.mbox"
    path.write_bytes(text.encode("utf-8"))
    return types.SimpleNamespace(
        source_id="sources/box.mbox",
        path=str(path),
        media_type="application/mbox",
        content_hash="h",
    )


def find_batch(batches, entity):
    found = [b for b in batches if field(b, "entity") == entity]
    assert len(found) == 1, "expected exactly one " + repr(entity) + " batch"
    return found[0]


def rows_as_dicts(batch):
    columns = list(field(batch, "columns"))
    out = []
    for row in field(batch, "rows"):
        if isinstance(row, dict):
            out.append(dict(row))
        else:
            out.append(dict(zip(columns, list(row))))
    return out


def claim_row(ledger):
    batch = find_batch(field(ledger, "batches"), "claim")
    rows = [r for r in rows_as_dicts(batch) if r.get("claim_key") == CLAIM_KEY]
    assert len(rows) == 1, rows_as_dicts(batch)
    return rows[0]


def run(tmp_path, sub, text):
    source = make_source(tmp_path, sub, text)
    d = tmp_path / (sub + "-d")
    d.mkdir()
    result = conversation_pipeline.build_conversations(
        [source],
        model="m",
        call=stub,
        passes=1,
        ledger_dir=str(d / "led"),
        now="2026-12-20T11:00:00Z",
    )
    ledger = field(result, "ledger")
    assert ledger is not None
    return ledger


def test_same_speaker_newest_wins_regardless_of_file_order(tmp_path):
    ledger = run(tmp_path, "one", MARCH + JAN_ADA)
    assert claim_row(ledger)["current_value"] == "2000"
    assert field(ledger, "open") == 0
    disc = rows_as_dicts(find_batch(field(ledger, "batches"), "discrepancy"))
    assert len(disc) == 1, disc
    assert disc[0]["kind"] == "superseded"
    assert disc[0]["suggested_check"] == (
        "Ada gave 2000 on 2024-03-04, after 1000 on 2024-01-15. "
        "Confirm the earlier value no longer holds."
    )


def test_different_speaker_later_value_stays_open_conflict(tmp_path):
    ledger = run(tmp_path, "two", MARCH + JAN_BO)
    assert claim_row(ledger)["current_value"] == "2000"
    assert field(ledger, "open") == 1
    disc = rows_as_dicts(find_batch(field(ledger, "batches"), "discrepancy"))
    assert len(disc) == 1, disc
    assert disc[0]["kind"] == "value_conflict"
    assert disc[0]["suggested_check"].startswith(
        "Different speakers give different values: 2000"
    )