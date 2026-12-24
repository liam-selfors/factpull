# hotdocs-criterion: sha256:661d6e1096b1dd897271e594c928542f6a64823ecec8acc26b2ad25dd585a87c
import hashlib
import importlib.util
import json
import os
import sys
import types
from pathlib import Path

import conversation_pipeline


SOURCE_ID = "sources/box.mbox"
QUOTE_2000 = "Project Alpha costs 2000 dollars"
QUOTE_1000 = "Project Alpha costs 1000 dollars"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(p for p in Path(conversation_pipeline.__file__).resolve().parents if p.name == "gen")


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    candidates = []
    local = Path(".").resolve() / "gen" / slug
    if local.is_dir():
        candidates.append(local)
    candidates.append(_gen_dir() / slug)
    for base in candidates:
        flat = base / (module_name + ".py")
        pkg = base / module_name / "__init__.py"
        path = flat if flat.is_file() else (pkg if pkg.is_file() else None)
        if path is None:
            continue
        existing = sys.modules.get(module_name)
        if existing is not None and getattr(existing, "__file__", None):
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        spec = importlib.util.spec_from_file_location(module_name, path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        spec.loader.exec_module(module)
        return module
    raise AssertionError("dependency not found: " + slug)


def _empty_instance(schema):
    if not isinstance(schema, dict):
        return None
    if "enum" in schema:
        return schema["enum"][0]
    t = schema.get("type")
    if isinstance(t, list):
        t = t[0]
    if t == "object":
        props = schema.get("properties", {})
        return {k: _empty_instance(props.get(k, {})) for k in schema.get("required", [])}
    if t == "array":
        return []
    if t == "string":
        return ""
    if t in ("number", "integer"):
        return 0
    if t == "boolean":
        return False
    return None


def stub(system, user, schema, **kwargs):
    props = schema.get("properties", {}) if isinstance(schema, dict) else {}
    if "facts" in props:
        facts = []
        if "Project Alpha" in user:
            facts.append({"kind": "entity", "entity_type": "project", "entity_name": "Project Alpha",
                          "quote": "Project Alpha", "confidence": 0.95})
        for amount, quote in (("2000", QUOTE_2000), ("1000", QUOTE_1000)):
            if quote in user:
                facts.append({"kind": "attribute", "entity_type": "project", "entity_name": "Project Alpha",
                              "attribute": "cost", "value": amount, "value_type": "string",
                              "quote": quote, "confidence": 0.95})
        return {"facts": facts}
    if "links" in props:
        return {"links": []}
    return _empty_instance(schema)


MBOX = (
    "From ann@example.com Tue Mar 10 09:00:00 2026\n"
    "From: Ann Lee <ann@example.com>\n"
    "To: bo@example.com\n"
    "Subject: Alpha cost update\n"
    "Date: Tue, 10 Mar 2026 09:00:00 +0000\n"
    "Message-ID: <march@example.com>\n"
    "\n"
    "Project Alpha costs 2000 dollars.\n"
    "\n"
    "From ann@example.com Sat Jan 10 09:00:00 2026\n"
    "From: Ann Lee <ann@example.com>\n"
    "To: bo@example.com\n"
    "Subject: Alpha cost\n"
    "Date: Sat, 10 Jan 2026 09:00:00 +0000\n"
    "Message-ID: <january@example.com>\n"
    "\n"
    "Project Alpha costs 1000 dollars.\n"
    "\n"
)


def _make_source(d):
    src_dir = d / "sources"
    src_dir.mkdir(parents=True, exist_ok=True)
    path = src_dir / "box.mbox"
    data = MBOX.encode("utf-8")
    path.write_bytes(data)
    return types.SimpleNamespace(source_id=SOURCE_ID, path=str(path), media_type="application/mbox",
                                 content_hash=hashlib.sha256(data).hexdigest(), kind="text", meta={})


def _batch(batches, name):
    found = [b for b in batches if field(b, "entity") == name]
    assert len(found) == 1, "batch " + name + " not found exactly once"
    return found[0]


def _cost_cell_and_prov(result):
    batch = _batch(field(result, "batches"), "project")
    columns = list(field(batch, "columns"))
    rows = list(field(batch, "rows"))
    assert len(rows) == 1
    row = rows[0]
    key = row[columns.index("entity_key")]
    cell = row[columns.index("cost")]
    prov = [p for p in list(field(batch, "provenance"))
            if field(p, "field") == "cost" and str(field(p, "entity_key")) == str(key)]
    assert len(prov) == 1
    return cell, prov[0]


def test_ac_cpipe_013(tmp_path):
    d = tmp_path
    source = _make_source(d)
    led = str(d / "led")

    result = conversation_pipeline.build_conversations(
        [source], model="m", call=stub, passes=1, ledger_dir=led, now="2026-12-20T11:00:00Z")

    cell, prov = _cost_cell_and_prov(result)
    assert cell == "2000"
    assert field(prov, "source_id") == SOURCE_ID
    assert field(prov, "quote") == QUOTE_2000

    conv_modeler = _load_dep("conv-modeler")
    discrepancy_detector = _load_dep("discrepancy-detector")
    fact_ledger = _load_dep("fact-ledger")

    ledger = field(result, "ledger")
    assert ledger is not None
    claim_batch = _batch(field(ledger, "batches"), "claim")
    ccols = list(field(claim_batch, "columns"))
    all_batches = field(result, "batches")
    checked = 0
    for crow in field(claim_batch, "rows"):
        if crow[ccols.index("kind")] != "attribute":
            continue
        entity_type = crow[ccols.index("entity_type")]
        entity_name = crow[ccols.index("entity_name")]
        subject = crow[ccols.index("subject")]
        current_value = crow[ccols.index("current_value")]
        typed = _batch(all_batches, conv_modeler.table_name(entity_type))
        tcols = list(field(typed, "columns"))
        matches = [r for r in field(typed, "rows")
                   if r[tcols.index("name")] is not None
                   and r[tcols.index("name")].casefold() == entity_name.casefold()]
        assert matches, "no typed row for " + repr(entity_name)
        col = conv_modeler.table_name(subject)
        assert col in tcols
        typed_cell = matches[0][tcols.index(col)]
        if typed_cell is None:
            assert current_value is None
        else:
            assert discrepancy_detector.canonical(fact_ledger.normalize(typed_cell)) == current_value
        checked += 1
    assert checked >= 1

    current = field(ledger, "current")
    cost_keys = [k for k, v in current.items() if v[0] == "2000"]
    assert len(cost_keys) == 1
    claim_key = cost_keys[0]

    event = {"event_id": "e9", "at": "2026-12-20T12:00:00Z",
             "discrepancy_id": discrepancy_detector.discrepancy_id("value_conflict", claim_key),
             "action": "resolved", "actor": "person:liam", "note": "invoice", "value": "1500",
             "fingerprint": None}
    audit = os.path.join(led, "audit.jsonl")
    existing = ""
    if os.path.exists(audit):
        with open(audit, encoding="utf-8") as fh:
            existing = fh.read()
    with open(audit, "a", encoding="utf-8") as fh:
        if existing and not existing.endswith("\n"):
            fh.write("\n")
        fh.write(json.dumps(event) + "\n")

    result2 = conversation_pipeline.build_conversations(
        [source], model="m", call=stub, passes=1, ledger_dir=led, now="2026-12-20T13:00:00Z")

    cell2, prov2 = _cost_cell_and_prov(result2)
    assert cell2 == "1500"
    assert field(prov2, "source_id") == "factpull resolve"
    assert field(prov2, "location") == "2026-12-20T12:00:00Z"
    assert field(prov2, "quote") == "person:liam: invoice"
    assert float(field(prov2, "confidence")) == 1.0