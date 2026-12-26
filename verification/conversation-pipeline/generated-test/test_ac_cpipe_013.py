# hotdocs-criterion: sha256:6721507a1409f24bc6c2dc7121f247666f842a101f054cd69fefd81401ac9f77
import hashlib
import importlib.util
import json
import sys
import types
from pathlib import Path

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def tool_gen():
    here = Path(conversation_pipeline.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            return p
    return here.parent.parent


def dep(slug):
    name = slug.replace("-", "_")
    local = Path.cwd() / "gen" / slug
    base = local if local.is_dir() else tool_gen() / slug
    path = base / (name + ".py")
    if not path.is_file():
        path = base / name / "__init__.py"
    existing = sys.modules.get(name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(path, name)


def minimal(schema):
    if not isinstance(schema, dict):
        return None
    if "enum" in schema:
        return schema["enum"][0]
    t = schema.get("type")
    if isinstance(t, list):
        t = t[0]
    if t == "object":
        props = schema.get("properties", {})
        return {k: minimal(props.get(k, {})) for k in schema.get("required", [])}
    if t == "array":
        return []
    if t == "string":
        return ""
    if t in ("number", "integer"):
        return 0
    if t == "boolean":
        return False
    return None


QUOTES = [("Project Alpha costs 2000 dollars", "2000"), ("Project Alpha costs 1000 dollars", "1000")]


def stub(system, user, schema, model=None, cache_dir=None, **kwargs):
    props = schema.get("properties", {}) if isinstance(schema, dict) else {}
    if "facts" in props:
        facts = []
        for quote, value in QUOTES:
            if quote in user:
                facts.append({"kind": "attribute", "entity_type": "project", "entity_name": "Project Alpha",
                              "attribute": "cost", "value": value, "value_type": "integer",
                              "quote": quote, "confidence": 0.9})
        return {"facts": facts}
    if "links" in props:
        return {"links": []}
    return minimal(schema)


MBOX = (
    "From alice@example.com Mon Mar  3 10:00:00 2025\n"
    "From: Alice Smith <alice@example.com>\n"
    "To: bob@example.com\n"
    "Subject: Alpha budget\n"
    "Date: Mon, 03 Mar 2025 10:00:00 +0000\n"
    "Message-ID: <m2@example.com>\n"
    "\n"
    "Project Alpha costs 2000 dollars.\n"
    "\n"
    "From alice@example.com Wed Jan  8 10:00:00 2025\n"
    "From: Alice Smith <alice@example.com>\n"
    "To: bob@example.com\n"
    "Subject: Alpha budget\n"
    "Date: Wed, 08 Jan 2025 10:00:00 +0000\n"
    "Message-ID: <m1@example.com>\n"
    "\n"
    "Project Alpha costs 1000 dollars.\n"
    "\n"
)


def make_source(d):
    src_dir = d / "sources"
    src_dir.mkdir(parents=True, exist_ok=True)
    path = src_dir / "box.mbox"
    data = MBOX.encode("utf-8")
    path.write_bytes(data)
    return types.SimpleNamespace(source_id="sources/box.mbox", path=str(path), media_type="application/mbox",
                                 content_hash=hashlib.sha256(data).hexdigest(), kind="text", meta={})


def batch_named(batches, name):
    found = [b for b in batches if field(b, "entity") == name]
    assert found, "no batch " + repr(name)
    return found[0]


def cost_cell(result):
    b = batch_named(field(result, "batches"), "project")
    cols = list(field(b, "columns"))
    rows = list(field(b, "rows"))
    prov = list(field(b, "provenance"))
    assert len(rows) == 1
    row = rows[0]
    cost = row[cols.index("cost")]
    key = row[cols.index("entity_key")]
    p = [r for r in prov if field(r, "field") == "cost" and str(field(r, "entity_key")) == str(key)]
    assert len(p) == 1
    return cost, p[0]


def test_ac_cpipe_013(tmp_path):
    d = tmp_path
    source = make_source(d)
    led = d / "led"

    result = conversation_pipeline.build_conversations([source], model="m", call=stub, passes=1,
                                                       ledger_dir=str(led), now="2026-12-20T11:00:00Z")
    cost, prov = cost_cell(result)
    assert cost == "2000"
    assert field(prov, "source_id") == "sources/box.mbox"
    assert field(prov, "quote") == "Project Alpha costs 2000 dollars"

    conv_modeler = dep("conv-modeler")
    detector = dep("discrepancy-detector")
    fact_ledger = dep("fact-ledger")

    ledger = field(result, "ledger")
    assert ledger is not None
    claim = batch_named(field(ledger, "batches"), "claim")
    ccols = list(field(claim, "columns"))
    typed = {field(b, "entity"): b for b in field(result, "batches")}
    checked = 0
    for crow in field(claim, "rows"):
        c = dict(zip(ccols, crow))
        if c.get("kind") != "attribute":
            continue
        tb = typed[conv_modeler.table_name(c["entity_type"])]
        tcols = list(field(tb, "columns"))
        matches = [r for r in field(tb, "rows")
                   if r[tcols.index("name")] is not None
                   and r[tcols.index("name")].casefold() == c["entity_name"].casefold()]
        assert matches, c
        cell = matches[0][tcols.index(conv_modeler.table_name(c["subject"]))]
        got = None if cell is None else detector.canonical(fact_ledger.normalize(cell))
        assert got == c["current_value"], (c, cell)
        checked += 1
    assert checked >= 1

    keys = []
    for per in field(ledger, "fact_claims"):
        for k in per:
            if k is not None and k not in keys:
                keys.append(k)
    current = field(ledger, "current")
    keys = [k for k in keys if k in current]
    assert len(keys) == 1
    claim_key = keys[0]

    event = {"event_id": "e9", "at": "2026-12-20T12:00:00Z",
             "discrepancy_id": detector.discrepancy_id("value_conflict", claim_key),
             "action": "resolved", "actor": "person:liam", "note": "invoice", "value": "1500",
             "fingerprint": None}
    audit = led / "audit.jsonl"
    led.mkdir(parents=True, exist_ok=True)
    existing = audit.read_text(encoding="utf-8") if audit.exists() else ""
    prefix = "" if existing == "" or existing.endswith("\n") else "\n"
    with open(audit, "a", encoding="utf-8") as f:
        f.write(prefix + json.dumps(event, ensure_ascii=False, sort_keys=True) + "\n")

    result2 = conversation_pipeline.build_conversations([source], model="m", call=stub, passes=1,
                                                        ledger_dir=str(led), now="2026-12-20T13:00:00Z")
    cost2, prov2 = cost_cell(result2)
    assert cost2 == "1500"
    assert field(prov2, "source_id") == "factpull resolve"
    assert field(prov2, "location") == "2026-12-20T12:00:00Z"
    assert field(prov2, "quote") == "person:liam: invoice"
    assert field(prov2, "confidence") == 1.0