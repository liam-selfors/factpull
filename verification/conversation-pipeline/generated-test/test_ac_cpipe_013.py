# hotdocs-criterion: sha256:db60ca2fc4a4479af7dd86d56b8b2c7313330913198821e2f75245d12cef9dbe
import hashlib
import importlib.util
import json
import os
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(p for p in Path(conversation_pipeline.__file__).resolve().parents if p.name == "gen")


def load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    path = base / (module_name + ".py")
    if not path.is_file():
        path = base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and os.path.realpath(f) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


MBOX = (
    "From ann@example.com Tue Mar 10 09:00:00 2026\n"
    "From: Ann Lee <ann@example.com>\n"
    "To: bob@example.com\n"
    "Subject: Alpha budget update\n"
    "Date: Tue, 10 Mar 2026 09:00:00 +0000\n"
    "Message-ID: <m2@example.com>\n"
    "\n"
    "Project Alpha costs 2000 dollars.\n"
    "\n"
    "From ann@example.com Sat Jan 10 09:00:00 2026\n"
    "From: Ann Lee <ann@example.com>\n"
    "To: bob@example.com\n"
    "Subject: Alpha budget\n"
    "Date: Sat, 10 Jan 2026 09:00:00 +0000\n"
    "Message-ID: <m1@example.com>\n"
    "\n"
    "Project Alpha costs 1000 dollars.\n"
    "\n"
)


def _default(schema):
    if not isinstance(schema, dict):
        return None
    if "enum" in schema:
        return schema["enum"][0]
    t = schema.get("type")
    if isinstance(t, list):
        t = t[0] if t else None
    if t == "object":
        props = schema.get("properties", {})
        return {k: _default(props.get(k, {})) for k in schema.get("required", [])}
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


def stub(system, user, schema, *, model=None, cache_dir=None, **kwargs):
    props = schema.get("properties", {}) if isinstance(schema, dict) else {}
    if "facts" in props and isinstance(user, str) and user.startswith("Source: "):
        text = user.split("\n\n", 1)[1] if "\n\n" in user else user
        facts = []
        matches = list(re.finditer(r"Project Alpha costs (\d+) dollars", text))
        if matches:
            facts.append({"kind": "entity", "entity_type": "project", "entity_name": "Project Alpha",
                          "quote": "Project Alpha", "confidence": 0.9})
        for m in matches:
            facts.append({"kind": "attribute", "entity_type": "project", "entity_name": "Project Alpha",
                          "attribute": "cost", "value": m.group(1), "value_type": "amount",
                          "quote": m.group(0), "confidence": 0.9})
        return {"facts": facts}
    return _default(schema)


def _batch(batches, name):
    for b in batches:
        if field(b, "entity") == name:
            return b
    return None


def _prov(batch):
    return list(field(batch, "provenance"))


def _project_cost(result):
    batch = _batch(field(result, "batches"), "project")
    assert batch is not None
    columns = list(field(batch, "columns"))
    rows = list(field(batch, "rows"))
    assert len(rows) == 1
    row = rows[0]
    key = row[columns.index("entity_key")]
    prov = [p for p in _prov(batch)
            if field(p, "field") == "cost" and str(field(p, "entity_key")) == str(key)]
    assert len(prov) == 1
    return row[columns.index("cost")], prov[0], batch


def test_ac_cpipe_013(tmp_path):
    d = tmp_path
    (d / "sources").mkdir()
    box = d / "sources" / "box.mbox"
    box.write_bytes(MBOX.encode("utf-8"))
    source = SimpleNamespace(source_id="sources/box.mbox", path=str(box), media_type="application/mbox",
                             content_hash=hashlib.sha256(box.read_bytes()).hexdigest())
    led = d / "led"

    result = conversation_pipeline.build_conversations(
        [source], model="m", call=stub, passes=1, ledger_dir=str(led), now="2026-12-20T11:00:00Z")

    cost, prov, _ = _project_cost(result)
    assert cost == "2000"
    assert field(prov, "source_id") == "sources/box.mbox"
    assert field(prov, "quote") == "Project Alpha costs 2000 dollars"

    conv_modeler = load_dep("conv-modeler")
    detector = load_dep("discrepancy-detector")
    fact_ledger = load_dep("fact-ledger")

    ledger = field(result, "ledger")
    assert ledger is not None
    claim = _batch(field(ledger, "batches"), "claim")
    assert claim is not None
    ccols = list(field(claim, "columns"))
    batches = field(result, "batches")
    seen = 0
    for crow in field(claim, "rows"):
        c = dict(zip(ccols, crow))
        if c.get("kind") != "attribute":
            continue
        seen += 1
        typed = _batch(batches, conv_modeler.table_name(c["entity_type"]))
        assert typed is not None
        tcols = list(field(typed, "columns"))
        matching = [r for r in field(typed, "rows")
                    if r[tcols.index("name")].casefold() == c["entity_name"].casefold()]
        assert matching
        cell = matching[0][tcols.index(conv_modeler.table_name(c["subject"]))]
        if c["current_value"] is None:
            assert cell is None
        else:
            assert cell is not None
            assert detector.canonical(fact_ledger.normalize(cell)) == c["current_value"]
    assert seen >= 1

    keys = [k for k in field(ledger, "current") if "cost" in k]
    assert len(keys) == 1
    event = {"event_id": "e9", "at": "2026-12-20T12:00:00Z",
             "discrepancy_id": detector.discrepancy_id("value_conflict", keys[0]),
             "action": "resolved", "actor": "person:liam", "note": "invoice", "value": "1500",
             "fingerprint": None}
    with open(led / "audit.jsonl", "a", encoding="utf-8") as fh:
        fh.write(json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")

    result2 = conversation_pipeline.build_conversations(
        [source], model="m", call=stub, passes=1, ledger_dir=str(led), now="2026-12-20T13:00:00Z")

    cost2, prov2, _ = _project_cost(result2)
    assert cost2 == "1500"
    assert field(prov2, "source_id") == "factpull resolve"
    assert field(prov2, "location") == "2026-12-20T12:00:00Z"
    assert field(prov2, "quote") == "person:liam: invoice"
    assert field(prov2, "confidence") == 1.0