# hotdocs-criterion: sha256:ef264879b6b94c2c7d77b6af2a4a3e3cb991f0603a11d040bedb889cdf8e47cc
import hashlib
import json
import types
from pathlib import Path

import conversation_pipeline


MBOX_TEXT = (
    "From ada@example.com Thu Dec 10 09:00:00 2026\n"
    "From: Ada Lovelace <ada@example.com>\n"
    "To: bo@example.com\n"
    "Subject: Budget\n"
    "Date: Thu, 10 Dec 2026 09:00:00 +0000\n"
    "Message-ID: <m1@example.com>\n"
    "\n"
    "Project Alpha costs 2000 dollars.\n"
    "\n"
)


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _minimal(schema):
    if not isinstance(schema, dict):
        return None
    if "enum" in schema:
        return schema["enum"][0]
    t = schema.get("type")
    if isinstance(t, list):
        t = t[0]
    if t == "object":
        out = {}
        props = schema.get("properties", {})
        for name in schema.get("required", []):
            out[name] = _minimal(props.get(name, {}))
        return out
    if t == "array":
        return []
    if t == "string":
        return ""
    if t == "integer":
        return 0
    if t == "number":
        return 0
    if t == "boolean":
        return False
    return None


def stub_call(system, user, schema, **kwargs):
    props = schema.get("properties", {}) if isinstance(schema, dict) else {}
    if "facts" in props and "Project Alpha costs 2000 dollars" in user:
        return {"facts": [
            {"kind": "entity", "entity_type": "project", "entity_name": "Alpha",
             "quote": "Project Alpha", "confidence": 0.9},
            {"kind": "attribute", "entity_type": "project", "entity_name": "Alpha",
             "attribute": "cost", "value": "2000", "value_type": "amount",
             "quote": "Project Alpha costs 2000 dollars", "confidence": 0.9},
        ]}
    return _minimal(schema)


def _source(d):
    path = d / "sources" / "box.mbox"
    path.parent.mkdir(parents=True, exist_ok=True)
    data = MBOX_TEXT.encode("utf-8")
    path.write_bytes(data)
    return types.SimpleNamespace(
        source_id="sources/box.mbox",
        kind="text",
        path=str(path),
        media_type="application/mbox",
        content_hash=hashlib.sha256(data).hexdigest(),
        meta={},
    )


def _build(src, d, now):
    return conversation_pipeline.build_conversations(
        [src], model="stub-model", cache_dir=str(d / "cache"), call=stub_call,
        ledger_dir=str(d / "led"), now=now)


def _cost_cell(build):
    batch = next(b for b in field(build, "batches") if field(b, "entity") == "project")
    columns = list(field(batch, "columns"))
    rows = list(field(batch, "rows"))
    prov = list(field(batch, "provenance"))
    ki = columns.index("entity_key")
    ci = columns.index("cost")
    ni = columns.index("name")
    row = next(r for r in rows if r[ni] is not None and str(r[ni]).casefold() == "alpha")
    key = str(row[ki])
    prow = next(p for p in prov
                if field(p, "field") == "cost" and str(field(p, "entity_key")) == key)
    return row[ci], prow


def _claim_id_for(obs, build):
    if obs.get("claim_id") is not None:
        return obs["claim_id"]
    ledger = field(build, "ledger")
    for b in field(ledger, "batches"):
        cols = list(field(b, "columns"))
        if "claim_id" not in cols:
            continue
        rows = list(field(b, "rows"))
        if "observation_id" in cols:
            oi = cols.index("observation_id")
            for r in rows:
                if r[oi] == obs["observation_id"]:
                    return r[cols.index("claim_id")]
        if "claim_key" in cols:
            ki = cols.index("claim_key")
            for r in rows:
                if r[ki] == obs.get("claim_key"):
                    return r[cols.index("claim_id")]
    raise AssertionError("no claim_id found for observation")


def _append(path, record):
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


def test_ac_cpipe_014(tmp_path):
    d = tmp_path
    src = _source(d)
    first = _build(src, d, "2026-12-20T11:00:00Z")

    obs_lines = (d / "led" / "observations.jsonl").read_text(encoding="utf-8").splitlines()
    observations = [json.loads(line) for line in obs_lines if line.strip()]
    obs = next(o for o in observations if str(o["fact"].get("value")) == "2000")
    claim_id = _claim_id_for(obs, first)
    target = {
        "kind": "statement",
        "source_id": "sources/box.mbox",
        "claim_id": claim_id,
        "message_id": obs["message_id"],
        "stated_value": "2000",
        "quote": obs["fact"]["evidence"]["quote"],
    }
    record = {
        "correction_id": "x1", "at": "2026-12-20T12:00:00Z", "action": "corrected",
        "actor": "person:liam", "note": "invoice", "verb": "source_wrong",
        "value": "1800", "target": target,
    }
    corrections = d / "led" / "corrections.jsonl"
    _append(corrections, record)

    second = _build(src, d, "2026-12-20T13:00:00Z")
    cell, prow = _cost_cell(second)
    assert cell == "1800"
    assert field(prow, "source_id") == "sources/box.mbox"
    assert field(prow, "quote") == "Project Alpha costs 2000 dollars"
    assert field(prow, "location").endswith(
        "; corrected x1 by person:liam at 2026-12-20T12:00:00Z")

    withdrawn = dict(record)
    withdrawn["action"] = "withdrawn"
    withdrawn["at"] = "2026-12-20T14:00:00Z"
    _append(corrections, withdrawn)

    third = _build(src, d, "2026-12-20T15:00:00Z")
    cell, prow = _cost_cell(third)
    assert cell == "2000"
    assert "corrected" not in field(prow, "location")