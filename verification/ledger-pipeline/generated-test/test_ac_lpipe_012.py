# hotdocs-criterion: sha256:4dd7bf673fc83ebb868b1b07422f912b11c3935a5d8b9fb90c6e30e4f90f7927
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import ledger_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def load_tool_dependency(slug):
    gen = next(p for p in Path(ledger_pipeline.__file__).resolve().parents if p.name == "gen")
    module_name = slug.replace("-", "_")
    base = gen / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), module_name)


def make_fact(value, quote, source_id):
    return {
        "kind": "attribute",
        "entity_type": "contract",
        "entity_name": "Alder",
        "attribute": "value",
        "value": value,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": source_id,
            "location": {"start": 0, "end": 1},
            "quote": quote,
            "confidence": 0.9,
        },
    }


def batch_rows(build, entity):
    for batch in field(build, "batches"):
        if field(batch, "entity") == entity:
            columns = list(field(batch, "columns"))
            return [dict(zip(columns, row)) for row in field(batch, "rows")]
    raise AssertionError("no batch for table " + repr(entity))


def read_jsonl(path):
    out = []
    p = Path(path)
    if not p.is_file():
        return out
    for line in p.read_text(encoding="utf-8").splitlines():
        if line.strip():
            out.append(json.loads(line))
    return out


CLAIM_KEY = "attribute|contract|alder|value"
VC_ID = hashlib.sha256(("value_conflict|" + CLAIM_KEY).encode("utf-8")).hexdigest()[:16]


def test_ac_lpipe_012(tmp_path):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    d = tmp_path / "ledger"
    d.mkdir()

    a1 = make_fact("1000", "Alder is 1,000.", "a.eml")
    b1 = make_fact("10000", "The Alder contract is 10,000.", "b.eml")
    extractions = [
        {"source_id": "a.eml", "pass_no": 1, "prompt_version": "p", "facts": [[a1, "m1"]]},
        {"source_id": "b.eml", "pass_no": 1, "prompt_version": "p", "facts": [[b1, "m2"]]},
    ]
    current = {"a.eml": "h1", "b.eml": "h2"}

    first = ledger_pipeline.record_and_detect(
        extractions, current, ledger_dir=str(d), model_name="m",
        now="2026-12-26T10:00:00Z", repo_root=str(repo_root),
    )

    disc_rows = batch_rows(first, "discrepancy")
    vc = [r for r in disc_rows if r["claim_key"] == CLAIM_KEY and r["kind"] == "value_conflict"]
    assert len(vc) == 1, disc_rows
    assert vc[0]["status"] == "open"
    assert vc[0]["discrepancy_id"] == VC_ID

    record = {
        "correction_id": "x1",
        "at": "2026-12-26T11:00:00Z",
        "action": "corrected",
        "actor": "person:liam",
        "note": "per invoice",
        "verb": "source_wrong",
        "value": "1000",
        "target": {
            "kind": "statement",
            "source_id": "b.eml",
            "message_id": "m2",
            "quote": "The Alder contract is 10,000.",
            "stated_value": "10000",
            "entity_name": "Alder",
            "attribute": "value",
            "entity_type": None,
        },
    }
    with open(d / "corrections.jsonl", "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")

    correction_ledger = load_tool_dependency("correction-ledger")

    def correct(led):
        return correction_ledger.apply(led, {"a.eml": "h1", "b.eml": "h2"}, correction_ledger.read(str(d)))

    second = ledger_pipeline.record_and_detect(
        extractions, current, ledger_dir=str(d), model_name="m",
        now="2026-12-26T12:00:00Z", correct=correct, repo_root=str(repo_root),
    )

    # claim row's current value
    claim_rows = [r for r in batch_rows(second, "claim") if r["claim_key"] == CLAIM_KEY]
    assert len(claim_rows) == 1, claim_rows
    assert claim_rows[0]["current_value"] == "1000"

    # the value_conflict gets a "closed" event with the correction's note
    events = read_jsonl(d / "audit.jsonl")
    closed = [e for e in events if e.get("discrepancy_id") == VC_ID and e.get("action") == "closed"]
    assert len(closed) == 1, events
    assert closed[0]["note"] == "source corrected: x1"
    assert closed[0]["at"] == "2026-12-26T12:00:00Z"
    vc_events = [e for e in events if e.get("discrepancy_id") == VC_ID]
    assert vc_events[-1]["action"] == "closed"

    # corrections: the status row of x1 with status "applied"
    corrections = list(field(second, "corrections"))
    assert len(corrections) == 1, corrections
    assert field(corrections[0], "correction_id") == "x1"
    assert field(corrections[0], "status") == "applied"

    # observation batch row for b1
    obs_rows = batch_rows(second, "observation")
    b_rows = [r for r in obs_rows
              if r["source_id"] == "b.eml" and r["quote"] == "The Alder contract is 10,000."]
    assert b_rows, obs_rows
    assert any(
        r["value"] == "1000" and r["stated_value"] == "10000" and r["correction_id"] == "x1"
        for r in b_rows
    ), b_rows

    # the ledger file still holds b1 as stated
    stored = read_jsonl(d / "observations.jsonl")
    held = [o for o in stored if o.get("fact") == b1]
    assert held, stored
    assert all(o["fact"]["value"] == "10000" for o in held)
    assert not any(
        o.get("fact", {}).get("evidence", {}).get("source_id") == "b.eml"
        and o.get("fact", {}).get("value") == "1000"
        for o in stored
    )