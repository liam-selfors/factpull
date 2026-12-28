# hotdocs-criterion: sha256:43e68cae3fe6690cc3be81720018d43bc02c48b6eaf857aae87d5840be3071e5
import json
import re
import types

import conversation_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


MARCH_2000 = (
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
MARCH_2500 = MARCH_2000.replace("2000 dollars", "2500 dollars")
JANUARY = (
    "From a@x.org Mon Jan 15 09:00:00 2024\n"
    "From: Ada <a@x.org>\n"
    "To: Bo <b@x.org>\n"
    "Subject: Alpha budget\n"
    "Message-ID: <j@x.org>\n"
    "Date: Mon, 15 Jan 2024 09:00:00 +0000\n"
    "\n"
    "Project Alpha costs 1000 dollars.\n"
)

PATTERN = re.compile(r"Project Alpha costs (\d+) dollars")


def stub(system, user, schema, **kwargs):
    required = list(schema.get("required", []))
    if "facts" in required:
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
    return {k: [] for k in required}


TARGET = {
    "kind": "missing",
    "source_id": "sources/box.mbox",
    "message_id": "<m@x.org>",
    "quote": "Project Alpha costs 2000 dollars.",
    "entity_type": "project",
    "entity_name": "Lighthouse",
    "attribute": "sponsor",
}


def record(at, action):
    return {
        "correction_id": "x3",
        "at": at,
        "action": action,
        "actor": "person:ann",
        "note": "seen",
        "verb": "missing",
        "value": "Dana",
        "target": TARGET,
    }


def append_record(path, rec):
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n")


def write_box(path, march):
    path.write_bytes((march + JANUARY).encode("utf-8"))


def batches_of(build):
    out = []
    for b in field(build, "batches"):
        prov = field(b, "provenance")
        out.append({
            "entity": field(b, "entity"),
            "columns": list(field(b, "columns")),
            "rows": [list(r) for r in field(b, "rows")],
            "provenance": list(prov) if prov is not None else [],
        })
    return out


def find_batch(batches, entity):
    found = [b for b in batches if b["entity"] == entity]
    assert found, "no batch for " + repr(entity)
    return found[0]


def rows_named(batch, name):
    if "name" not in batch["columns"]:
        return []
    i = batch["columns"].index("name")
    return [r for r in batch["rows"] if r[i] == name]


def no_batch_has_row_named(batches, name):
    return all(not rows_named(b, name) for b in batches)


def entity_type(build, name):
    model = field(build, "model")
    for et in field(model, "entity_types"):
        if field(et, "name") == name:
            return et
    raise AssertionError("no entity type " + repr(name))


def field_names(et):
    return [field(f, "name") for f in field(et, "fields")]


def correction_status(build, cid):
    ledger = field(build, "ledger")
    assert ledger is not None
    rows = [r for r in field(ledger, "corrections") if field(r, "correction_id") == cid]
    assert len(rows) == 1, rows
    return rows[0]


def run(source, d, now):
    return conversation_pipeline.build_conversations(
        [source], model="m", call=stub, passes=1,
        ledger_dir=str(d / "led"), now=now)


def test_ac_cpipe_018(tmp_path):
    box = tmp_path / "box.mbox"
    write_box(box, MARCH_2000)
    source = types.SimpleNamespace(
        source_id="sources/box.mbox", path=str(box),
        media_type="application/mbox", content_hash="h")
    d = tmp_path / "d"
    (d / "led").mkdir(parents=True)
    corrections = d / "led" / "corrections.jsonl"
    append_record(corrections, record("2026-12-20T10:30:00Z", "corrected"))

    # --- first build ---
    build = run(source, d, "2026-12-20T11:00:00Z")
    ledger = field(build, "ledger")
    assert ledger is not None

    # the added claim's key, from the ledger's observation batch row correction:x3
    ledger_batches = []
    for b in field(ledger, "batches"):
        ledger_batches.append({
            "entity": field(b, "entity"),
            "columns": list(field(b, "columns")),
            "rows": [list(r) for r in field(b, "rows")],
        })
    obs = find_batch(ledger_batches, "observation")
    oi = obs["columns"].index("observation_id")
    ki = obs["columns"].index("claim_key")
    added = [r for r in obs["rows"] if r[oi] == "correction:x3"]
    assert len(added) == 1, added
    key = added[0][ki]
    current = field(ledger, "current")
    assert key in current
    entry = list(current[key])
    assert entry[0] == "dana"
    assert entry[1] is None
    # its only statement is the added one
    same_key = [r for r in obs["rows"] if r[ki] == key]
    assert len(same_key) == 1

    assert "sponsor" in field_names(entity_type(build, "project"))

    batches = batches_of(build)
    project = find_batch(batches, "project")
    cols = project["columns"]
    si = cols.index("sponsor")
    ek = cols.index("entity_key")
    light = rows_named(project, "Lighthouse")
    assert len(light) == 1
    assert light[0][si] == "Dana"
    alpha = rows_named(project, "Project Alpha")
    assert len(alpha) == 1
    assert alpha[0][si] is None

    prov = [p for p in project["provenance"]
            if field(p, "entity") == "project"
            and str(field(p, "entity_key")) == str(light[0][ek])
            and field(p, "field") == "sponsor"]
    assert len(prov) == 1, prov
    p = prov[0]
    assert field(p, "source_id") == "sources/box.mbox"
    assert field(p, "quote") == "Project Alpha costs 2000 dollars."
    assert str(field(p, "location")).endswith(
        "; entered by person:ann at 2026-12-20T10:30:00Z (x3)")

    fact = find_batch(batches, "fact")
    ni = fact["columns"].index("entity_name")
    assert any(r[ni] == "Lighthouse" for r in fact["rows"])

    assert field(correction_status(build, "x3"), "status") == "applied"

    # --- second build: the quote is gone ---
    write_box(box, MARCH_2500)
    source.content_hash = "h2"
    build2 = run(source, d, "2026-12-20T12:00:00Z")
    st = correction_status(build2, "x3")
    assert field(st, "status") == "not_applied"
    assert field(st, "reason") == "statement_gone"
    assert no_batch_has_row_named(batches_of(build2), "Lighthouse")
    assert "sponsor" not in field_names(entity_type(build2, "project"))

    # --- third build: withdrawn, source as at first ---
    append_record(corrections, record("2026-12-20T13:00:00Z", "withdrawn"))
    write_box(box, MARCH_2000)
    source.content_hash = "h"
    build3 = run(source, d, "2026-12-20T14:00:00Z")
    assert no_batch_has_row_named(batches_of(build3), "Lighthouse")
    assert field(correction_status(build3, "x3"), "status") == "withdrawn"