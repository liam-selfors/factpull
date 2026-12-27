# hotdocs-criterion: sha256:222fbe649f22b7bd019887add3ca3c292f85156993f21ba20f26ff06baa1f867
import hashlib
import json
import os
import types

import conversation_pipeline


MODEL = "stub-model"
QUOTE = "Project Alpha costs 2000 dollars"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _default_for(schema):
    if not isinstance(schema, dict):
        return None
    if "enum" in schema and schema["enum"]:
        return schema["enum"][0]
    t = schema.get("type")
    if isinstance(t, list):
        t = t[0] if t else None
    if t == "object":
        props = schema.get("properties", {}) or {}
        return {k: _default_for(props.get(k, {})) for k in schema.get("required", [])}
    if t == "array":
        return []
    if t == "string":
        return ""
    if t in ("number", "integer"):
        return 0
    if t == "boolean":
        return False
    return None


def stub_call(system, user, schema, *, model=None, cache_dir=None, **kwargs):
    props = (schema or {}).get("properties", {}) or {}
    if "facts" in props:
        if QUOTE in user:
            return {"facts": [
                {"kind": "entity", "entity_type": "project", "entity_name": "Project Alpha",
                 "quote": "Project Alpha", "confidence": 0.9},
                {"kind": "attribute", "entity_type": "project", "entity_name": "Project Alpha",
                 "attribute": "cost", "value": "2000", "value_type": "amount",
                 "quote": QUOTE, "confidence": 0.9},
            ]}
        return {"facts": []}
    if "links" in props:
        return {"links": []}
    return _default_for(schema)


MBOX = (
    "From alice@example.com Mon Dec 14 10:00:00 2026\n"
    "From: Alice Example <alice@example.com>\n"
    "To: bob@example.com\n"
    "Subject: Budget\n"
    "Date: Mon, 14 Dec 2026 10:00:00 +0000\n"
    "Message-ID: <m1@example.com>\n"
    "\n"
    "Project Alpha costs 2000 dollars.\n"
    "\n"
)


def _make_source(d):
    src_dir = d / "sources"
    src_dir.mkdir(parents=True, exist_ok=True)
    path = src_dir / "box.mbox"
    data = MBOX.encode("utf-8")
    path.write_bytes(data)
    return types.SimpleNamespace(
        source_id="sources/box.mbox",
        path=str(path),
        media_type="application/mbox",
        content_hash=hashlib.sha256(data).hexdigest(),
        kind="text",
        meta={},
    )


def _build(d, source, now):
    return conversation_pipeline.build_conversations(
        [source],
        model=MODEL,
        cache_dir=str(d / "cache"),
        call=stub_call,
        ledger_dir=str(d / "led"),
        now=now,
        repo_root=str(d),
    )


def _project_cost(build):
    for batch in field(build, "batches"):
        if field(batch, "entity") == "project" and "cost" in list(field(batch, "columns")):
            columns = list(field(batch, "columns"))
            rows = list(field(batch, "rows"))
            prov = [p for p in field(batch, "provenance") if field(p, "field") == "cost"]
            return columns, rows, prov
    raise AssertionError("no project batch with a cost column")


def _read_jsonl(path):
    out = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                out.append(json.loads(line))
    return out


def _append_jsonl(path, record):
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


def test_correction_applies_then_withdrawal_restores(tmp_path):
    d = tmp_path
    source = _make_source(d)

    _build(d, source, "2026-12-20T11:00:00Z")

    observations = _read_jsonl(str(d / "led" / "observations.jsonl"))
    obs = next(o for o in observations
               if field(o, "fact").get("value") is not None and str(field(o, "fact")["value"]) == "2000")
    fact = obs["fact"]
    target = {
        "kind": "statement",
        "source_id": "sources/box.mbox",
        "message_id": obs["message_id"],
        "quote": fact["evidence"]["quote"],
        "stated_value": "2000",
        "entity_name": fact["entity_name"],
        "attribute": fact["attribute"],
        "entity_type": None,
    }
    record = {
        "correction_id": "x1",
        "at": "2026-12-20T12:00:00Z",
        "action": "corrected",
        "actor": "person:liam",
        "note": "invoice",
        "verb": "source_wrong",
        "target": target,
        "value": "1800",
    }
    corrections = str(d / "led" / "corrections.jsonl")
    assert not os.path.exists(corrections)
    _append_jsonl(corrections, record)

    build = _build(d, source, "2026-12-20T13:00:00Z")
    columns, rows, prov = _project_cost(build)
    assert len(rows) == 1
    assert rows[0][columns.index("cost")] == "1800"
    assert len(prov) == 1
    assert field(prov[0], "source_id") == "sources/box.mbox"
    assert field(prov[0], "quote") == QUOTE
    assert field(prov[0], "location").endswith(
        "; corrected x1 by person:liam at 2026-12-20T12:00:00Z")

    withdrawn = dict(record)
    withdrawn["action"] = "withdrawn"
    withdrawn["at"] = "2026-12-20T14:00:00Z"
    _append_jsonl(corrections, withdrawn)

    build = _build(d, source, "2026-12-20T15:00:00Z")
    columns, rows, prov = _project_cost(build)
    assert len(rows) == 1
    assert rows[0][columns.index("cost")] == "2000"
    assert len(prov) == 1
    assert "corrected" not in field(prov[0], "location")