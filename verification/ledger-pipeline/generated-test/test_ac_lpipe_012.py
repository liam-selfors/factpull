# hotdocs-criterion: sha256:64edda7fa432320282e459e192d83a8c6d05ac7c7ad822887334b47f68a6e277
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


def load_tool_dep(slug):
    gen = next(p for p in Path(ledger_pipeline.__file__).resolve().parents if p.name == "gen")
    base = gen / slug
    module_name = slug.replace("-", "_")
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def discrepancy_id(kind, claim_key):
    return hashlib.sha256((kind + "|" + claim_key).encode("utf-8")).hexdigest()[:16]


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
    raise AssertionError("no batch for " + entity)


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
    vc_id = discrepancy_id("value_conflict", KEY)

    build1 = ledger_pipeline.record_and_detect(
        extractions, dict(CURRENT), ledger_dir=str(d), model_name="m",
        now="2026-12-26T10:00:00Z", repo_root=str(repo_root),
    )

    open_rows = batch_rows(build1, "open_discrepancy")
    vc_rows = [r for r in open_rows if r["discrepancy_id"] == vc_id]
    assert len(vc_rows) == 1
    assert vc_rows[0]["kind"] == "value_conflict"
    disc_rows = [r for r in batch_rows(build1, "discrepancy") if r["discrepancy_id"] == vc_id]
    assert len(disc_rows) == 1
    assert disc_rows[0]["claim_key"] == KEY
    assert disc_rows[0]["status"] == "open"

    # Find b1's observation and its claim ID.
    observations = read_jsonl(d / "observations.jsonl")
    b_obs = [o for o in observations if o["fact"]["evidence"]["source_id"] == "b.eml"]
    assert len(b_obs) == 1
    b_obs_id = b_obs[0]["observation_id"]
    claims = read_jsonl(d / "claims.jsonl")
    b_claims = [c for c in claims if c["observation_id"] == b_obs_id]
    assert len(b_claims) == 1
    b_claim_id = b_claims[0]["claim_id"]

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
    with open(d / "corrections.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")

    correction_ledger = load_tool_dep("correction-ledger")

    def correct(led):
        return correction_ledger.apply(led, dict(CURRENT), correction_ledger.read(str(d)))

    build2 = ledger_pipeline.record_and_detect(
        extractions, dict(CURRENT), ledger_dir=str(d), model_name="m",
        now="2026-12-26T12:00:00Z", correct=correct, repo_root=str(repo_root),
    )

    claim_rows = [r for r in batch_rows(build2, "claim") if r["claim_key"] == KEY]
    assert len(claim_rows) == 1
    assert claim_rows[0]["current_value"] == "1000"

    events = read_jsonl(d / "audit.jsonl")
    vc_events = [e for e in events if e["discrepancy_id"] == vc_id]
    assert vc_events
    closed = [e for e in vc_events if e["action"] == "closed"]
    assert len(closed) == 1
    assert closed[0]["note"] == "source corrected: x1"
    assert closed[0]["at"] == "2026-12-26T12:00:00Z"
    assert vc_events[-1]["action"] == "closed"

    corrections = list(field(build2, "corrections"))
    assert len(corrections) == 1
    assert field(corrections[0], "correction_id") == "x1"
    assert field(corrections[0], "status") == "applied"

    obs_rows = [r for r in batch_rows(build2, "observation") if r["observation_id"] == b_obs_id]
    assert len(obs_rows) == 1
    assert obs_rows[0]["value"] == "1000"
    assert obs_rows[0]["stated_value"] == "10000"
    assert obs_rows[0]["correction_id"] == "x1"

    stored = [o for o in read_jsonl(d / "observations.jsonl") if o["observation_id"] == b_obs_id]
    assert len(stored) == 1
    assert stored[0]["fact"]["value"] == "10000"