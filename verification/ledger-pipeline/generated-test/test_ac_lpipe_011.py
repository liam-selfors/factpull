# hotdocs-criterion: sha256:f416610d8b407792042fc5636fcb4e442c56d15a19cfc4d9ea9eeddd6a4d5585
import json
from pathlib import Path

import ledger_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


KEY = "attribute|project|alpha|cost"


def make_fact(entity_type, entity_name, attribute, value, source_id):
    return {
        "kind": "attribute",
        "entity_type": entity_type,
        "entity_name": entity_name,
        "attribute": attribute,
        "value": value,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": source_id,
            "location": {"start": 0, "end": 1},
            "quote": "q",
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


def batch_named(build, name):
    for b in field(build, "batches"):
        if field(b, "entity") == name:
            return b
    raise AssertionError("no batch named " + name)


def claim_row(build, claim_key):
    b = batch_named(build, "claim")
    cols = list(field(b, "columns"))
    for row in field(b, "rows"):
        rec = dict(zip(cols, row))
        if rec["claim_key"] == claim_key:
            return rec
    raise AssertionError("no claim row for " + claim_key)


def test_ac_lpipe_011(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    d = tmp_path / "d"
    d.mkdir()

    a1 = make_fact("project", "Alpha", "cost", "1000", "a.eml")
    b1 = make_fact("project", "Alpha", "cost", "1000", "b.eml")
    extractions = [
        {"source_id": "a.eml", "pass_no": 1, "prompt_version": "p", "facts": [[a1, "m1"]]},
        {"source_id": "b.eml", "pass_no": 1, "prompt_version": "p", "facts": [[b1, "m2"]]},
    ]
    current = {"a.eml": "h1", "b.eml": "h2"}

    build = ledger_pipeline.record_and_detect(
        extractions, current, ledger_dir=str(d), model_name="m",
        now="2026-12-20T11:00:00Z", repo_root=str(root))

    observations = read_jsonl(d / "observations.jsonl")
    obs_source = {o["observation_id"]: o["fact"]["evidence"]["source_id"] for o in observations}

    claims = read_jsonl(d / "claims.jsonl")
    recs = [r for r in claims if r["claim_key"] == KEY]
    ids = []
    for r in recs:
        if r["claim_id"] not in ids:
            ids.append(r["claim_id"])
    assert len(ids) == 2
    first_id, second_id = ids
    first_rec = next(r for r in recs if r["claim_id"] == first_id)
    second_rec = next(r for r in recs if r["claim_id"] == second_id)
    assert obs_source[first_rec["observation_id"]] == "a.eml"
    assert obs_source[second_rec["observation_id"]] == "b.eml"

    row = claim_row(build, KEY)
    assert row["claim_id"] == first_id
    assert row["group_id"] == first_id

    groups_path = d / "groups.jsonl"
    groups = read_jsonl(groups_path)
    assert len(groups) == 1
    assert groups[0]["claim_id"] == second_id
    assert groups[0]["group"] == first_id
    assert groups[0]["at"] == "2026-12-20T11:00:00Z"

    veto = batch_named(build, "claim_veto")
    assert list(field(veto, "rows")) == []

    groups_bytes = groups_path.read_bytes()
    build2 = ledger_pipeline.record_and_detect(
        extractions, current, ledger_dir=str(d), model_name="m",
        now="2026-12-20T12:00:00Z", repo_root=str(root))
    assert groups_path.read_bytes() == groups_bytes
    assert claim_row(build2, KEY)["group_id"] == first_id

    # Second scenario: one source, two passes, keys differ, one claim ID.
    e = tmp_path / "e"
    e.mkdir()
    v1 = make_fact("decision", "Power source", "choice", "battery", "m.eml")
    v2 = make_fact("decision", "Power source", "value", "battery", "m.eml")
    extractions_m = [
        {"source_id": "m.eml", "pass_no": 1, "prompt_version": "p", "facts": [[v1, "m1"]]},
        {"source_id": "m.eml", "pass_no": 2, "prompt_version": "p", "facts": [[v2, "m1"]]},
    ]
    build3 = ledger_pipeline.record_and_detect(
        extractions_m, {"m.eml": "h3"}, ledger_dir=str(e), model_name="m",
        now="2026-12-20T11:00:00Z", repo_root=str(root))
    r1 = claim_row(build3, "attribute|decision|power source|choice")
    r2 = claim_row(build3, "attribute|decision|power source|value")
    assert r1["group_id"] is not None
    assert r1["group_id"] == r2["group_id"]