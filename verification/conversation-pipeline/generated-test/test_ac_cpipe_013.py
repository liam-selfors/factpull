# hotdocs-criterion: sha256:661d6e1096b1dd897271e594c928542f6a64823ecec8acc26b2ad25dd585a87c
import hashlib
import importlib.util
import json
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


def dep_path(slug):
    module_name = slug.replace("-", "_")
    candidates = []
    local = Path.cwd() / "gen" / slug
    if local.is_dir():
        candidates.append(local)
    try:
        here = Path(conversation_pipeline.__file__).resolve()
        gen = None
        for p in here.parents:
            if p.name == "gen":
                gen = p
                break
        if gen is not None:
            candidates.append(gen / slug)
    except Exception:
        pass
    for base in candidates:
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    raise AssertionError("dependency not found: " + slug)


def load_dep(slug):
    module_name = slug.replace("-", "_")
    path = dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


SOURCE_ID = "sources/box.mbox"
Q_MARCH = "Project Alpha costs 2000 dollars"
Q_JAN = "Project Alpha costs 1000 dollars"

MBOX = (
    "From ada@example.com Mon Mar  2 10:00:00 2026\n"
    "From: Ada Lovelace <ada@example.com>\n"
    "To: bo@example.com\n"
    "Subject: Alpha update\n"
    "Date: Mon, 02 Mar 2026 10:00:00 +0000\n"
    "Message-ID: <m2@example.com>\n"
    "\n"
    "Project Alpha costs 2000 dollars.\n"
    "\n"
    "From ada@example.com Thu Jan  8 10:00:00 2026\n"
    "From: Ada Lovelace <ada@example.com>\n"
    "To: bo@example.com\n"
    "Subject: Alpha budget\n"
    "Date: Thu, 08 Jan 2026 10:00:00 +0000\n"
    "Message-ID: <m1@example.com>\n"
    "\n"
    "Project Alpha costs 1000 dollars.\n"
)


def minimal(schema):
    if not isinstance(schema, dict):
        return None
    if "enum" in schema:
        return schema["enum"][0]
    t = schema.get("type")
    if isinstance(t, list):
        non_null = [x for x in t if x != "null"]
        t = non_null[0] if non_null else (t[0] if t else None)
    if t == "object" or "properties" in schema:
        props = schema.get("properties", {})
        return {k: minimal(props.get(k, {})) for k in schema.get("required", [])}
    if t == "array":
        return []
    if t == "string":
        return ""
    if t in ("number", "integer"):
        lo = schema.get("minimum", 0)
        return lo if t == "number" else int(lo)
    if t == "boolean":
        return False
    return None


def make_stub(fe):
    def stub(system, user, schema, *args, **kwargs):
        if schema == fe.SCHEMA:
            facts = []
            for quote, value in ((Q_MARCH, "2000"), (Q_JAN, "1000")):
                if quote in user:
                    if not facts:
                        facts.append({"kind": "entity", "entity_type": "project",
                                      "entity_name": "Alpha", "quote": quote,
                                      "confidence": 0.9})
                    facts.append({"kind": "attribute", "entity_type": "project",
                                  "entity_name": "Alpha", "attribute": "cost",
                                  "value": value, "value_type": "integer",
                                  "quote": quote, "confidence": 0.9})
            return {"facts": facts}
        if schema == fe.LINK_SCHEMA:
            return {"links": []}
        return minimal(schema)
    return stub


def batch_named(batches, name):
    for b in batches:
        if field(b, "entity") == name:
            return b
    return None


def cost_cell_and_prov(result):
    batch = batch_named(field(result, "batches"), "project")
    assert batch is not None
    cols = list(field(batch, "columns"))
    rows = list(field(batch, "rows"))
    assert len(rows) == 1
    row = rows[0]
    key = row[cols.index("entity_key")]
    cell = row[cols.index("cost")]
    provs = [p for p in list(field(batch, "provenance"))
             if field(p, "entity") == "project" and str(field(p, "entity_key")) == str(key)
             and field(p, "field") == "cost"]
    assert len(provs) == 1
    return cell, provs[0]


def check_cells_agree(result):
    cm = load_dep("conv-modeler")
    dd = load_dep("discrepancy-detector")
    fl = load_dep("fact-ledger")
    ledger = field(result, "ledger")
    assert ledger is not None
    claim = batch_named(field(ledger, "batches"), "claim")
    assert claim is not None
    ccols = list(field(claim, "columns"))
    batches = field(result, "batches")
    checked = 0
    for crow in field(claim, "rows"):
        if crow[ccols.index("kind")] != "attribute":
            continue
        etype = crow[ccols.index("entity_type")]
        ename = crow[ccols.index("entity_name")]
        subject = crow[ccols.index("subject")]
        cur = crow[ccols.index("current_value")]
        typed = batch_named(batches, cm.table_name(etype))
        assert typed is not None, etype
        tcols = list(field(typed, "columns"))
        matches = [r for r in field(typed, "rows")
                   if r[tcols.index("name")] is not None
                   and r[tcols.index("name")].casefold() == ename.casefold()]
        assert matches, ename
        cell = matches[0][tcols.index(cm.table_name(subject))]
        if cur is None:
            assert cell is None
        else:
            assert cell is not None
            assert dd.canonical(fl.normalize(cell)) == cur
        checked += 1
    assert checked >= 1


def test_ac_cpipe_013(tmp_path):
    d = tmp_path
    (d / "sources").mkdir()
    box = d / "sources" / "box.mbox"
    box.write_bytes(MBOX.encode("utf-8"))
    source = SimpleNamespace(source_id=SOURCE_ID, path=str(box), media_type="application/mbox",
                             content_hash=hashlib.sha256(box.read_bytes()).hexdigest(), kind="text",
                             meta={})
    fe = load_dep("fact-extractor")
    stub = make_stub(fe)

    result = conversation_pipeline.build_conversations(
        [source], model="m", call=stub, passes=1, ledger_dir=str(d / "led"),
        now="2026-12-20T11:00:00Z")

    cell, prov = cost_cell_and_prov(result)
    assert cell == "2000"
    assert field(prov, "source_id") == SOURCE_ID
    assert field(prov, "quote") == Q_MARCH
    check_cells_agree(result)

    current = field(field(result, "ledger"), "current")
    keys = [k for k, v in current.items() if v[0] == "2000"]
    assert len(keys) == 1
    claim_key = keys[0]

    dd = load_dep("discrepancy-detector")
    event = {"event_id": "e9", "at": "2026-12-20T12:00:00Z",
             "discrepancy_id": dd.discrepancy_id("value_conflict", claim_key),
             "action": "resolved", "actor": "person:liam", "note": "invoice",
             "value": "1500", "fingerprint": None}
    audit = d / "led" / "audit.jsonl"
    prefix = ""
    if audit.exists():
        text = audit.read_text(encoding="utf-8")
        if text and not text.endswith("\n"):
            prefix = "\n"
    with open(audit, "a", encoding="utf-8") as fh:
        fh.write(prefix + json.dumps(event) + "\n")

    result2 = conversation_pipeline.build_conversations(
        [source], model="m", call=stub, passes=1, ledger_dir=str(d / "led"),
        now="2026-12-20T13:00:00Z")

    cell2, prov2 = cost_cell_and_prov(result2)
    assert cell2 == "1500"
    assert field(prov2, "source_id") == "factpull resolve"
    assert field(prov2, "location") == "2026-12-20T12:00:00Z"
    assert field(prov2, "quote") == "person:liam: invoice"
    assert float(field(prov2, "confidence")) == 1.0