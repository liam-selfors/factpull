# hotdocs-criterion: sha256:6c36f20ac0779292615869ecbe9790033ef65c510285b3dc264befbbe58fd5ac
import re
import types

import conversation_pipeline


MSG_MARCH = (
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

MSG_JAN_ADA = (
    "From a@x.org Mon Jan 15 09:00:00 2024\n"
    "From: Ada <a@x.org>\n"
    "To: Bo <b@x.org>\n"
    "Subject: Alpha budget\n"
    "Message-ID: <j@x.org>\n"
    "Date: Mon, 15 Jan 2024 09:00:00 +0000\n"
    "\n"
    "Project Alpha costs 1000 dollars.\n"
)

MSG_JAN_BO = (
    "From b@x.org Mon Jan 15 09:00:00 2024\n"
    "From: Bo <b@x.org>\n"
    "To: Ada <a@x.org>\n"
    "Subject: Alpha budget\n"
    "Message-ID: <j@x.org>\n"
    "Date: Mon, 15 Jan 2024 09:00:00 +0000\n"
    "\n"
    "Project Alpha costs 1000 dollars.\n"
)

CLAIM_KEY = "attribute|project|project alpha|cost"
PATTERN = re.compile(r"Project Alpha costs (\d+) dollars")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _minimal(schema):
    if not isinstance(schema, dict):
        return None
    if "enum" in schema:
        return schema["enum"][0]
    t = schema.get("type")
    if isinstance(t, list):
        non_null = [x for x in t if x != "null"]
        t = non_null[0] if non_null else "null"
    if t == "object" or (t is None and "properties" in schema):
        props = schema.get("properties", {})
        return {k: _minimal(props.get(k, {})) for k in schema.get("required", [])}
    if t == "array":
        return []
    if t == "string":
        return ""
    if t in ("integer", "number"):
        return schema.get("minimum", 0)
    if t == "boolean":
        return False
    return None


def stub(*args, **kwargs):
    system = args[0] if len(args) > 0 else kwargs.get("system")
    user = args[1] if len(args) > 1 else kwargs.get("user")
    schema = args[2] if len(args) > 2 else kwargs.get("schema")
    props = schema.get("properties", {}) if isinstance(schema, dict) else {}
    if "facts" in props:
        facts = []
        for m in PATTERN.finditer(user or ""):
            facts.append({
                "kind": "attribute", "entity_type": "project", "entity_name": "Project Alpha",
                "attribute": "cost", "value": int(m.group(1)), "value_type": "integer",
                "quote": m.group(0), "confidence": 0.9,
            })
        return {"facts": facts}
    return _minimal(schema)


def _batch(ledger, name):
    for b in field(ledger, "batches"):
        if field(b, "entity") == name:
            return b
    raise AssertionError("no batch " + repr(name))


def _rows_as_dicts(batch):
    cols = list(field(batch, "columns"))
    return [dict(zip(cols, row)) for row in field(batch, "rows")]


def _run(tmp_path, sub, text):
    src_dir = tmp_path / ("src-" + sub)
    src_dir.mkdir()
    box = src_dir / "box.mbox"
    box.write_bytes(text.encode("utf-8"))
    d = tmp_path / ("d-" + sub)
    d.mkdir()
    source = types.SimpleNamespace(
        source_id="sources/box.mbox", path=str(box),
        media_type="application/mbox", content_hash="h",
    )
    result = conversation_pipeline.build_conversations(
        [source], model="m", call=stub, passes=1,
        ledger_dir=str(d / "led"), now="2026-12-20T11:00:00Z",
    )
    ledger = field(result, "ledger")
    assert ledger is not None
    claim_rows = [r for r in _rows_as_dicts(_batch(ledger, "claim")) if CLAIM_KEY in r.values()]
    assert len(claim_rows) == 1, claim_rows
    disc_rows = _rows_as_dicts(_batch(ledger, "discrepancy"))
    return ledger, claim_rows[0], disc_rows


def test_same_speaker_newest_statement_is_current(tmp_path):
    ledger, claim, discs = _run(tmp_path, "ada", MSG_MARCH + MSG_JAN_ADA)
    assert claim["current_value"] == "2000"
    assert field(ledger, "open") == 0
    assert len(discs) == 1, discs
    assert discs[0]["kind"] == "superseded"
    assert discs[0]["suggested_check"] == (
        "cost changed to 2000; earlier 1000. Confirm the earlier value no longer holds."
    )


def test_different_speaker_stays_open_conflict(tmp_path):
    ledger, claim, discs = _run(tmp_path, "bo", MSG_MARCH + MSG_JAN_BO)
    assert claim["current_value"] == "2000"
    assert field(ledger, "open") == 1
    assert len(discs) == 1, discs
    assert discs[0]["kind"] == "value_conflict"
    assert discs[0]["suggested_check"].startswith(
        "Different speakers give different values: 2000"
    )