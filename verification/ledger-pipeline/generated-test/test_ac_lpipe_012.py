# hotdocs-criterion: sha256:569718a5fe4d5594f408198fbb1defdb012921cfe423f71222e754972f86d849
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import ledger_pipeline


KEY = "attribute|contract|alder|value"
CURRENT = {"a.eml": "h1", "b.eml": "h2"}


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def load_correction_ledger():
    gen = next(p for p in Path(ledger_pipeline.__file__).resolve().parents if p.name == "gen")
    base = gen / "correction-ledger"
    flat = base / "correction_ledger.py"
    path = flat if flat.is_file() else base / "correction_ledger" / "__init__.py"
    resolved = str(path.resolve())
    existing = sys.modules.get("correction_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        if str(Path(existing.__file__).resolve()) == resolved:
            return existing
    return load_module(str(path), "correction_ledger")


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


def read_jsonl(path):
    out = []
    p = Path(path)
    if not p.exists():
        return out
    for line in p.read_text(encoding="utf-8").splitlines():
        if line.strip():
            out.append(json.loads(line))
    return out


def batch_rows(build, entity):
    for batch in field(build, "batches"):
        if field(batch, "entity") == entity:
            columns = list(field(batch, "columns"))
            return [dict(zip(columns, row)) for row in field(batch, "rows")]
    raise AssertionError("no batch for table " + repr(entity))


def discrepancy_id(kind, claim_key):
    return hashlib.sha256((kind + "|" + claim_key).encode("utf-8")).hexdigest()[:16]


def test_ac_lpipe_012_correction_closes_value_conflict(tmp_path):
    a1 = make_fact("1000", "Alder is 1,000.", "a.eml")
    b1 = make_fact("10000", "The Alder contract is 10,000.", "b.eml")
    extractions = [
        {"source_id": "a.eml", "pass_no": 1, "prompt_version": "p", "facts": [[a1, "m1"]]},
        {"source_id": "b.eml", "pass_no": 1, "prompt_version": "p", "facts": [[b1, "m2"]]},
    ]
    d = tmp_path / "ledger"
    d.mkdir()
    root = tmp_path / "root"
    root.mkdir()

    build1 = ledger_pipeline.record_and_detect(
        extractions, dict(CURRENT), ledger_dir=str(d), model_name="m",
        now="2026-12-26T10:00:00Z", repo_root=str(root),
    )

    vc_id = discrepancy_id("value_conflict", KEY)
    disc1 = batch_rows(build1, "discrepancy")
    vc_rows = [r for r in disc1 if r["claim_key"] == KEY and r["kind"] == "value_conflict"]
    assert len(vc_rows) == 1
    assert vc_rows[0]["status"] == "open"
    assert vc_rows[0]["discrepancy_id"] == vc_id

    # b1's claim ID from claims.jsonl
    observations = read_jsonl(d / "observations.jsonl")
    b_obs = [o for o in observations if o["fact"]["evidence"]["source_id"] == "b.eml"]
    assert len(b_obs) == 1
    claims = read_jsonl(d / "claims.jsonl")
    b_claim = [c for c in claims if c["observation_id"] == b_obs[0]["observation_id"]]
    assert len(b_claim) == 1
    b_claim_id = b_claim[0]["claim_id"]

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
            "claim_id": b_claim_id,
            "message_id": "m2",
            "stated_value": "10000",
            "quote": "The Alder contract is 10,000.",
        },
    }
    with open(d / "corrections.jsonl", "w", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")

    cl = load_correction_ledger()
    ledger_dir = str(d)

    def correct(led):
        return cl.apply(led, {"a.eml": "h1", "b.eml": "h2"}, cl.read(ledger_dir))

    build2 = ledger_pipeline.record_and_detect(
        extractions, dict(CURRENT), ledger_dir=str(d), model_name="m",
        now="2026-12-26T12:00:00Z", correct=correct, repo_root=str(root),
    )

    # claim's current value is the corrected one
    claim_rows = [r for r in batch_rows(build2, "claim") if r["claim_key"] == KEY]
    assert len(claim_rows) == 1
    assert claim_rows[0]["current_value"] == "1000"

    # the value_conflict is closed with the correction's note
    events = read_jsonl(d / "audit.jsonl")
    closed = [
        e for e in events
        if e["discrepancy_id"] == vc_id and e["action"] == "closed"
        and e["at"] == "2026-12-26T12:00:00Z"
    ]
    assert len(closed) == 1
    assert closed[0]["note"] == "source corrected: x1"
    vc_events = [e for e in events if e["discrepancy_id"] == vc_id]
    assert vc_events[-1]["action"] == "closed"
    disc2 = batch_rows(build2, "discrepancy")
    assert not [r for r in disc2 if r["discrepancy_id"] == vc_id and r["status"] == "open"]

    # corrections holds x1's status row, applied
    corrections = list(field(build2, "corrections"))
    assert len(corrections) == 1
    assert field(corrections[0], "correction_id") == "x1"
    assert field(corrections[0], "status") == "applied"

    # observation batch row for b1 shows corrected and stated values
    obs_rows = [
        r for r in batch_rows(build2, "observation")
        if r["source_id"] == "b.eml" and r["quote"] == "The Alder contract is 10,000."
    ]
    assert len(obs_rows) == 1
    assert obs_rows[0]["value"] == "1000"
    assert obs_rows[0]["stated_value"] == "10000"
    assert obs_rows[0]["correction_id"] == "x1"

    # the ledger file keeps b1 as stated
    observations_after = read_jsonl(d / "observations.jsonl")
    stored_b = [o for o in observations_after if o["fact"]["evidence"]["source_id"] == "b.eml"]
    assert any(o["fact"] == b1 and o["fact"]["value"] == "10000" for o in stored_b)
    assert not any(o["fact"]["value"] == "1000" for o in stored_b)