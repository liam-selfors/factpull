# hotdocs-criterion: sha256:7592b17b4b07ffa3e40d1abaa1113f5eebb078851125a9d8358b75650fb7316e
import re
import types

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


MBOX = (
    "From a@x.org Mon Mar  4 10:00:00 2024\n"
    "From: Ada <a@x.org>\n"
    "To: Bo <b@x.org>\n"
    "Subject: Alpha\n"
    "Message-ID: <m@x.org>\n"
    "Date: Mon, 4 Mar 2024 10:00:00 +0000\n"
    "\n"
    "Project Alpha costs 2000 dollars.\n"
    "\n"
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


def _minimal(schema):
    if not isinstance(schema, dict):
        return None
    if "enum" in schema:
        return schema["enum"][0]
    t = schema.get("type")
    if isinstance(t, list):
        t = t[0] if t else None
    if t == "object" or (t is None and "properties" in schema):
        props = schema.get("properties", {})
        return {k: _minimal(props.get(k, {})) for k in schema.get("required", [])}
    if t == "array":
        return []
    if t == "string":
        return ""
    if t in ("number", "integer"):
        return schema.get("minimum", 0)
    if t == "boolean":
        return False
    if t == "null":
        return None
    return None


def stub(system, user, schema, **kwargs):
    props = schema.get("properties", {}) if isinstance(schema, dict) else {}
    if "facts" in props:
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
    return _minimal(schema)


def _rows_of(batch):
    columns = list(field(batch, "columns"))
    rows = [list(r) for r in field(batch, "rows")]
    return columns, rows


def test_ac_cpipe_012(tmp_path):
    d = tmp_path
    (d / "sources").mkdir()
    path = d / "sources" / "box.mbox"
    path.write_bytes(MBOX.encode("utf-8"))
    source = types.SimpleNamespace(
        source_id="sources/box.mbox",
        path=str(path),
        media_type="application/mbox",
        content_hash="h",
    )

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
    batches = list(field(ledger, "batches"))

    claim_batches = [b for b in batches if field(b, "entity") == "claim"]
    assert len(claim_batches) == 1
    columns, rows = _rows_of(claim_batches[0])
    key = "attribute|project|project alpha|cost"
    matching = [r for r in rows if key in r]
    assert len(matching) == 1, rows
    assert matching[0][columns.index("current_value")] == "2000"

    assert field(ledger, "open") == 0

    disc_batches = [b for b in batches if field(b, "entity") == "discrepancy"]
    assert len(disc_batches) == 1
    dcols, drows = _rows_of(disc_batches[0])
    assert len(drows) == 1, drows
    row = drows[0]
    assert row[dcols.index("kind")] == "superseded"
    assert row[dcols.index("suggested_check")] == (
        "cost changed to 2000; earlier 1000. Confirm the earlier value no longer holds."
    )