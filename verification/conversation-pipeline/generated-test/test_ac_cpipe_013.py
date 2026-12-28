# hotdocs-criterion: sha256:0f20fad59cdd4bc411260e0b0dfa88c7544f5e875723c9eae9235915b367d741
import hashlib
import importlib.util
import json
import sys
import types
from pathlib import Path

import conversation_pipeline


QUOTE_NEW = "Project Alpha costs 2000 dollars"
QUOTE_OLD = "Project Alpha costs 1000 dollars"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _dep_path(slug):
    name = slug.replace("-", "_")
    candidates = []
    local = Path.cwd() / "gen" / slug
    if local.is_dir():
        candidates.append(local)
    gen = next(p for p in Path(conversation_pipeline.__file__).resolve().parents if p.name == "gen")
    candidates.append(gen / slug)
    for base in candidates:
        flat = base / (name + ".py")
        if flat.is_file():
            return flat
        pkg = base / name / "__init__.py"
        if pkg.is_file():
            return pkg
    raise AssertionError("dependency not found: " + slug)


def dep(slug):
    name = slug.replace("-", "_")
    path = _dep_path(slug)
    existing = sys.modules.get(name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), name)


def _minimal(schema):
    if not isinstance(schema, dict):
        return None
    if "const" in schema:
        return schema["const"]
    if "enum" in schema:
        return schema["enum"][0]
    for key in ("anyOf", "oneOf"):
        if key in schema and schema[key]:
            return _minimal(schema[key][0])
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
    if t == "integer":
        return int(schema.get("minimum", 0))
    if t == "number":
        return schema.get("minimum", 0)
    if t == "boolean":
        return False
    return None


def stub(system, user, schema, *args, **kwargs):
    facts_schema = (schema or {}).get("properties", {}).get("facts", {})
    item_props = facts_schema.get("items", {}).get("properties", {}) if isinstance(facts_schema, dict) else {}
    if "quote" in item_props and "kind" in item_props:
        facts = []
        for quote, value in ((QUOTE_NEW, "2000"), (QUOTE_OLD, "1000")):
            if quote in user:
                facts.append({"kind": "attribute", "entity_type": "project",
                              "entity_name": "Project Alpha", "attribute": "cost",
                              "value": value, "value_type": "string",
                              "quote": quote, "confidence": 0.95})
        return {"facts": facts}
    return _minimal(schema)


MBOX = (
    "From alice@example.com Tue Mar  3 10:00:00 2026\n"
    "From: Alice Example <alice@example.com>\n"
    "To: bob@example.com\n"
    "Subject: Alpha budget\n"
    "Message-ID: <m2@example.com>\n"
    "Date: Tue, 03 Mar 2026 10:00:00 +0000\n"
    "\n"
    "Project Alpha costs 2000 dollars.\n"
    "\n"
    "From alice@example.com Thu Jan 15 10:00:00 2026\n"
    "From: Alice Example <alice@example.com>\n"
    "To: bob@example.com\n"
    "Subject: Alpha budget\n"
    "Message-ID: <m1@example.com>\n"
    "Date: Thu, 15 Jan 2026 10:00:00 +0000\n"
    "\n"
    "Project Alpha costs 1000 dollars.\n"
    "\n"
)


def _source(d):
    src_dir = d / "sources"
    src_dir.mkdir(parents=True, exist_ok=True)
    path = src_dir / "box.mbox"
    data = MBOX.encode("utf-8")
    path.write_bytes(data)
    return types.SimpleNamespace(source_id="sources/box.mbox", path=str(path),
                                 media_type="application/mbox",
                                 content_hash=hashlib.sha256(data).hexdigest())


def _batch(batches, name):
    for b in batches:
        if field(b, "entity") == name:
            return b
    raise AssertionError("no batch " + name)


def _cost_cell_and_prov(result):
    batch = _batch(field(result, "batches"), "project")
    rows = field(batch, "rows")
    assert len(rows) == 1
    cols = list(field(batch, "columns"))
    row = dict(zip(cols, rows[0]))
    key = row["entity_key"]
    provs = [p for p in field(batch, "provenance")
             if field(p, "field") == "cost" and str(field(p, "entity_key")) == str(key)]
    assert len(provs) == 1
    return row["cost"], provs[0]


def test_ac_cpipe_013(tmp_path):
    d = tmp_path
    source = _source(d)
    led = d / "led"

    result = conversation_pipeline.build_conversations(
        [source], model="m", call=stub, passes=1, ledger_dir=str(led),
        now="2026-12-20T11:00:00Z")

    cell, prov = _cost_cell_and_prov(result)
    assert cell == "2000"
    assert field(prov, "source_id") == "sources/box.mbox"
    assert field(prov, "quote") == QUOTE_NEW

    ledger = field(result, "ledger")
    assert ledger is not None

    conv_modeler = dep("conv-modeler")
    detector = dep("discrepancy-detector")
    fact_ledger = dep("fact-ledger")

    claim_batch = _batch(field(ledger, "batches"), "claim")
    claim_cols = list(field(claim_batch, "columns"))
    claim_rows = [dict(zip(claim_cols, r)) for r in field(claim_batch, "rows")]
    attr_rows = [r for r in claim_rows if r["kind"] == "attribute"]
    assert attr_rows
    all_batches = field(result, "batches")
    for c in attr_rows:
        typed = _batch(all_batches, conv_modeler.table_name(c["entity_type"]))
        tcols = list(field(typed, "columns"))
        trows = [dict(zip(tcols, r)) for r in field(typed, "rows")]
        matches = [r for r in trows
                   if str(r["name"]).casefold() == str(c["entity_name"]).casefold()]
        assert matches, c
        tcell = matches[0][conv_modeler.table_name(c["subject"])]
        if tcell is None:
            assert c["current_value"] is None
        else:
            assert detector.canonical(fact_ledger.normalize(tcell)) == c["current_value"]

    current = field(ledger, "current")
    cost_keys = [k for k, v in current.items() if v[0] == "2000"]
    assert len(cost_keys) == 1
    claim_key = cost_keys[0]

    event = {"event_id": "e9", "at": "2026-12-20T12:00:00Z",
             "discrepancy_id": detector.discrepancy_id("value_conflict", claim_key),
             "action": "resolved", "actor": "person:liam", "note": "invoice",
             "value": "1500", "fingerprint": None}
    audit = led / "audit.jsonl"
    existing = audit.read_text(encoding="utf-8") if audit.exists() else ""
    prefix = "" if existing == "" or existing.endswith("\n") else "\n"
    with open(audit, "a", encoding="utf-8") as fh:
        fh.write(prefix + json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")

    result2 = conversation_pipeline.build_conversations(
        [source], model="m", call=stub, passes=1, ledger_dir=str(led),
        now="2026-12-20T13:00:00Z")

    cell2, prov2 = _cost_cell_and_prov(result2)
    assert cell2 == "1500"
    assert field(prov2, "source_id") == "factpull resolve"
    assert field(prov2, "location") == "2026-12-20T12:00:00Z"
    assert field(prov2, "quote") == "person:liam: invoice"
    assert float(field(prov2, "confidence")) == 1.0