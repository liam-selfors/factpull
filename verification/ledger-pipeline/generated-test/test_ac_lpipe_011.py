# hotdocs-criterion: sha256:48413626aa11e9d72354410f791502ce3725bf0555f11f5536679156def0b375
import json
from pathlib import Path

import ledger_pipeline


KEY = "attribute|project|alpha|cost"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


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
    p = Path(path)
    if not p.exists():
        return []
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        if line.strip():
            out.append(json.loads(line))
    return out


def batch_for(build, entity):
    for b in field(build, "batches"):
        if field(b, "entity") == entity:
            return b
    raise AssertionError("no batch for " + entity)


def rows_as_dicts(batch):
    cols = list(field(batch, "columns"))
    return [dict(zip(cols, row)) for row in field(batch, "rows")]


def claim_row(build, claim_key):
    rows = [r for r in rows_as_dicts(batch_for(build, "claim")) if r["claim_key"] == claim_key]
    assert len(rows) == 1, rows
    return rows[0]


def obs_sources(d):
    runs = {r["run_id"]: r["source_id"] for r in read_jsonl(Path(d) / "runs.jsonl")}
    return {o["observation_id"]: runs[o["run_id"]] for o in read_jsonl(Path(d) / "observations.jsonl")}


def test_ac_lpipe_011_group_names(tmp_path):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    d = tmp_path / "ledger_d"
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
        now="2026-12-20T11:00:00Z", repo_root=str(repo_root))

    # claims.jsonl: two claim IDs for KEY, one per source, first for a.eml
    sources = obs_sources(d)
    records = [r for r in read_jsonl(d / "claims.jsonl") if r["claim_key"] == KEY]
    ids = []
    id_source = {}
    for r in records:
        if r["claim_id"] not in ids:
            ids.append(r["claim_id"])
            id_source[r["claim_id"]] = sources[r["observation_id"]]
    assert len(ids) == 2, records
    first_id, second_id = ids
    assert id_source[first_id] == "a.eml"
    assert id_source[second_id] == "b.eml"

    # claim batch row
    row = claim_row(build, KEY)
    assert row["claim_id"] == first_id
    assert row["group_id"] == first_id

    # groups.jsonl
    groups_path = d / "groups.jsonl"
    groups = read_jsonl(groups_path)
    assert groups == [{"claim_id": second_id, "group": first_id, "at": "2026-12-20T11:00:00Z"}]

    # claim_veto has no rows
    assert list(field(batch_for(build, "claim_veto"), "rows")) == []

    # second call
    groups_bytes = groups_path.read_bytes()
    build2 = ledger_pipeline.record_and_detect(
        extractions, current, ledger_dir=str(d), model_name="m",
        now="2026-12-20T12:00:00Z", repo_root=str(repo_root))
    assert groups_path.read_bytes() == groups_bytes
    assert claim_row(build2, KEY)["group_id"] == first_id


def test_ac_lpipe_011_one_id_two_keys_same_group(tmp_path):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    e = tmp_path / "ledger_e"
    e.mkdir()

    v1 = make_fact("decision", "Power source", "choice", "battery", "m.eml")
    v2 = make_fact("decision", "Power source", "value", "battery", "m.eml")
    extractions = [
        {"source_id": "m.eml", "pass_no": 1, "prompt_version": "p", "facts": [[v1, "m1"]]},
        {"source_id": "m.eml", "pass_no": 2, "prompt_version": "p", "facts": [[v2, "m1"]]},
    ]
    build = ledger_pipeline.record_and_detect(
        extractions, {"m.eml": "h3"}, ledger_dir=str(e), model_name="m",
        now="2026-12-20T11:00:00Z", repo_root=str(repo_root))

    r1 = claim_row(build, "attribute|decision|power source|choice")
    r2 = claim_row(build, "attribute|decision|power source|value")
    assert r1["group_id"] is not None
    assert r1["group_id"] == r2["group_id"]