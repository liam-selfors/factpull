# hotdocs-criterion: sha256:83076123276ca1cd1a005e06a5db451b181368b7f1a840d91585cf7b06223242
import hashlib
import json
import types
from pathlib import Path

import conversation_pipeline


QUOTE = "Project Alpha costs 2000 dollars"
SOURCE_ID = "sources/box.mbox"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


MBOX = (
    "From alice@example.com Mon Dec 14 10:00:00 2026\n"
    "From: Alice Example <alice@example.com>\n"
    "To: bob@example.com\n"
    "Subject: Budget\n"
    "Message-ID: <m1@example.com>\n"
    "Date: Mon, 14 Dec 2026 10:00:00 +0000\n"
    "\n"
    "Project Alpha costs 2000 dollars.\n"
    "\n"
)


def _minimal(schema):
    if not isinstance(schema, dict):
        return None
    if "enum" in schema:
        return schema["enum"][0]
    t = schema.get("type")
    if isinstance(t, list):
        t = t[0] if t else None
    if t == "object" or (t is None and "properties" in schema):
        props = schema.get("properties", {}) or {}
        out = {}
        for key in schema.get("required", []) or []:
            out[key] = _minimal(props.get(key, {}))
        return out
    if t == "array":
        return []
    if t == "string":
        return ""
    if t in ("number", "integer"):
        return 0
    if t == "boolean":
        return False
    if t == "null":
        return None
    return None


def stub_call(system, user, schema, **kwargs):
    props = schema.get("properties", {}) if isinstance(schema, dict) else {}
    if "facts" in props:
        facts = []
        if QUOTE in user:
            facts = [
                {"kind": "entity", "entity_type": "project", "entity_name": "Alpha",
                 "quote": "Project Alpha", "confidence": 0.9},
                {"kind": "attribute", "entity_type": "project", "entity_name": "Alpha",
                 "attribute": "cost", "value": "2000", "value_type": "string",
                 "quote": QUOTE, "confidence": 0.9},
            ]
        return {"facts": facts}
    if "links" in props:
        return {"links": []}
    return _minimal(schema)


def _source(path):
    data = Path(path).read_bytes()
    return types.SimpleNamespace(
        source_id=SOURCE_ID,
        path=str(path),
        media_type="application/mbox",
        content_hash=hashlib.sha256(data).hexdigest(),
    )


def _build(d, src, now):
    return conversation_pipeline.build_conversations(
        [src],
        model="stub-model",
        cache_dir=str(d / "cache"),
        call=stub_call,
        ledger_dir=str(d / "led"),
        now=now,
        repo_root=str(d),
    )


def _cost_and_prov(build):
    batches = field(build, "batches")
    project = [b for b in batches if field(b, "entity") == "project"]
    assert project, "no project batch"
    batch = project[0]
    columns = list(field(batch, "columns"))
    assert "cost" in columns
    rows = list(field(batch, "rows"))
    assert len(rows) == 1
    row = rows[0]
    key = row[columns.index("entity_key")]
    cost = row[columns.index("cost")]
    prov = [
        p for p in list(field(batch, "provenance"))
        if field(p, "field") == "cost" and str(field(p, "entity_key")) == str(key)
    ]
    assert len(prov) == 1
    return cost, prov[0]


def _write_record(d, record):
    path = d / "led" / "corrections.jsonl"
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


def test_ac_cpipe_014(tmp_path):
    d = tmp_path
    (d / "sources").mkdir()
    mbox = d / "sources" / "box.mbox"
    mbox.write_bytes(MBOX.encode("utf-8"))
    src = _source(mbox)

    _build(d, src, "2026-12-20T11:00:00Z")

    obs_path = d / "led" / "observations.jsonl"
    observations = [json.loads(line) for line in obs_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    chosen = None
    for obs in observations:
        fact = obs.get("fact") or {}
        if fact.get("kind") == "attribute" and str(fact.get("value")) == "2000":
            chosen = obs
            break
    assert chosen is not None, "no observation with value 2000"
    fact = chosen["fact"]
    target = {
        "kind": "statement",
        "source_id": SOURCE_ID,
        "message_id": chosen["message_id"],
        "quote": fact["evidence"]["quote"],
        "stated_value": "2000",
        "entity_name": fact["entity_name"],
        "attribute": fact["attribute"],
        "entity_type": None,
    }
    corrected = {
        "correction_id": "x1",
        "at": "2026-12-20T12:00:00Z",
        "action": "corrected",
        "actor": "person:liam",
        "note": "invoice",
        "verb": "source_wrong",
        "target": target,
        "value": "1800",
    }
    _write_record(d, corrected)

    build = _build(d, src, "2026-12-20T13:00:00Z")
    cost, prov = _cost_and_prov(build)
    assert cost == "1800"
    assert field(prov, "source_id") == SOURCE_ID
    assert field(prov, "quote") == QUOTE
    assert str(field(prov, "location")).endswith(
        "; corrected x1 by person:liam at 2026-12-20T12:00:00Z"
    )

    withdrawn = dict(corrected)
    withdrawn["action"] = "withdrawn"
    withdrawn["at"] = "2026-12-20T14:00:00Z"
    _write_record(d, withdrawn)

    build = _build(d, src, "2026-12-20T15:00:00Z")
    cost, prov = _cost_and_prov(build)
    assert cost == "2000"
    assert "corrected" not in str(field(prov, "location"))