# hotdocs-criterion: sha256:9f368ae562ddcab51095c777b6ad3fe8bbe5dae2efa1463fa986f423bc8da387
import json
from pathlib import Path

import ledger_pipeline


KEY = "attribute|project|alpha|cost"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_fact(source_id):
    return {
        "kind": "attribute",
        "entity_type": "project",
        "entity_name": "Alpha",
        "attribute": "cost",
        "value": "1000",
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
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if line.strip():
            out.append(json.loads(line))
    return out


def batch_named(build, name):
    for b in field(build, "batches"):
        if field(b, "entity") == name:
            return b
    raise AssertionError("no batch named " + name)


def claim_row(build):
    b = batch_named(build, "claim")
    columns = list(field(b, "columns"))
    rows = [list(r) for r in field(b, "rows")]
    ki = columns.index("claim_key")
    matching = [r for r in rows if r[ki] == KEY]
    assert len(matching) == 1, rows
    return dict(zip(columns, matching[0]))


def test_ac_lpipe_011(tmp_path):
    d = tmp_path / "ledger"
    d.mkdir()
    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    a1 = make_fact("a.eml")
    b1 = make_fact("b.eml")
    extractions = [
        {"source_id": "a.eml", "pass_no": 1, "prompt_version": "p", "facts": [[a1, "m1"]]},
        {"source_id": "b.eml", "pass_no": 1, "prompt_version": "p", "facts": [[b1, "m2"]]},
    ]
    current = {"a.eml": "h1", "b.eml": "h2"}

    build = ledger_pipeline.record_and_detect(
        extractions, current, ledger_dir=str(d), model_name="m",
        now="2026-12-20T11:00:00Z", repo_root=str(repo_root),
    )

    # claims.jsonl: two claim IDs for the key, first for a.eml
    claims = read_jsonl(d / "claims.jsonl")
    keyed = [r for r in claims if r["claim_key"] == KEY]
    ids = []
    first_obs = {}
    for r in keyed:
        if r["claim_id"] not in ids:
            ids.append(r["claim_id"])
            first_obs[r["claim_id"]] = r["observation_id"]
    assert len(ids) == 2, claims

    runs = {r["run_id"]: r for r in read_jsonl(d / "runs.jsonl")}
    obs = {o["observation_id"]: o for o in read_jsonl(d / "observations.jsonl")}

    def source_of(observation_id):
        return runs[obs[observation_id]["run_id"]]["source_id"]

    first_id, second_id = ids
    assert source_of(first_obs[first_id]) == "a.eml"
    assert source_of(first_obs[second_id]) == "b.eml"

    # claim batch row
    row = claim_row(build)
    assert row["claim_id"] == first_id
    assert row["group_id"] == first_id

    # groups.jsonl: exactly one line
    groups_path = d / "groups.jsonl"
    groups_text = groups_path.read_text(encoding="utf-8")
    lines = [ln for ln in groups_text.splitlines() if ln.strip()]
    assert len(lines) == 1, groups_text
    rec = json.loads(lines[0])
    assert rec == {"claim_id": second_id, "group": first_id, "at": "2026-12-20T11:00:00Z"}

    # claim_veto batch has no rows
    veto = batch_named(build, "claim_veto")
    assert list(field(veto, "rows")) == []

    # same call again, later
    build2 = ledger_pipeline.record_and_detect(
        extractions, current, ledger_dir=str(d), model_name="m",
        now="2026-12-20T12:00:00Z", repo_root=str(repo_root),
    )
    assert groups_path.read_text(encoding="utf-8") == groups_text
    row2 = claim_row(build2)
    assert row2["group_id"] == row["group_id"] == first_id