# hotdocs-criterion: sha256:2f5646b99504059982f3c01152e3ad5be1ba1f3c14fbcdf8273a91f8a77aed28
"""AC-LPIPE-011: record_and_detect names claim groups, gives the claim table
each claim's group_id, and writes the matcher's vetoes to claim_veto."""

import hashlib
import json
import os

import ledger_pipeline


NOW1 = "2026-12-20T11:00:00Z"
NOW2 = "2026-12-20T12:00:00Z"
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


def sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def compute_run_id(source_id, content_hash, model, prompt_version, pass_no, digest):
    return sha16("|".join([source_id, content_hash, model, prompt_version, str(pass_no), digest]))


def compute_observation_id(run_id, fact):
    return sha16(run_id + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


def read_jsonl(path):
    out = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                out.append(json.loads(line))
    return out


def batch_named(build, name):
    for batch in field(build, "batches"):
        if field(batch, "entity") == name:
            return batch
    raise AssertionError("no batch for table " + repr(name))


def claim_row(build, claim_key):
    batch = batch_named(build, "claim")
    columns = list(field(batch, "columns"))
    ki = columns.index("claim_key")
    found = [dict(zip(columns, row)) for row in field(batch, "rows") if row[ki] == claim_key]
    assert len(found) == 1, found
    return found[0]


def two_source_extractions():
    a1 = make_fact("project", "Alpha", "cost", "1000", "a.eml")
    b1 = make_fact("project", "Alpha", "cost", "1000", "b.eml")
    extractions = [
        {"source_id": "a.eml", "pass_no": 1, "prompt_version": "p", "facts": [[a1, "m1"]]},
        {"source_id": "b.eml", "pass_no": 1, "prompt_version": "p", "facts": [[b1, "m2"]]},
    ]
    return a1, b1, extractions


def test_two_sources_one_group_named_by_first_id(tmp_path):
    d = str(tmp_path / "ledger")
    os.makedirs(d)
    a1, b1, extractions = two_source_extractions()
    current = {"a.eml": "h1", "b.eml": "h2"}

    build = ledger_pipeline.record_and_detect(
        extractions, current, ledger_dir=d, model_name="m", now=NOW1
    )

    run_a = compute_run_id("a.eml", "h1", "m", "p", 1, ledger_pipeline.output_digest([[a1, "m1"]]))
    run_b = compute_run_id("b.eml", "h2", "m", "p", 1, ledger_pipeline.output_digest([[b1, "m2"]]))
    obs_a = compute_observation_id(run_a, a1)
    obs_b = compute_observation_id(run_b, b1)

    records = read_jsonl(os.path.join(d, "claims.jsonl"))
    for_key = [r for r in records if r["claim_key"] == KEY]
    ids = []
    for r in for_key:
        if r["claim_id"] not in ids:
            ids.append(r["claim_id"])
    assert len(ids) == 2, for_key
    by_obs = {r["observation_id"]: r for r in for_key}
    assert obs_a in by_obs and obs_b in by_obs
    first_id = for_key[0]["claim_id"]
    assert for_key[0]["observation_id"] == obs_a
    assert by_obs[obs_a]["claim_id"] == first_id
    second_id = by_obs[obs_b]["claim_id"]
    assert second_id != first_id

    row = claim_row(build, KEY)
    assert row["claim_id"] == first_id
    assert row["group_id"] == first_id

    groups_path = os.path.join(d, "groups.jsonl")
    groups = read_jsonl(groups_path)
    assert groups == [{"claim_id": second_id, "group": first_id, "at": NOW1}]

    veto = batch_named(build, "claim_veto")
    assert list(field(veto, "rows")) == []

    with open(groups_path, "rb") as fh:
        groups_bytes = fh.read()

    build2 = ledger_pipeline.record_and_detect(
        extractions, current, ledger_dir=d, model_name="m", now=NOW2
    )

    with open(groups_path, "rb") as fh:
        assert fh.read() == groups_bytes
    row2 = claim_row(build2, KEY)
    assert row2["group_id"] == row["group_id"]


def test_two_passes_joined_keys_share_group(tmp_path):
    e = str(tmp_path / "ledger_e")
    os.makedirs(e)
    v1 = make_fact("decision", "Power source", "choice", "battery", "m.eml")
    v2 = make_fact("decision", "Power source", "value", "battery", "m.eml")
    extractions = [
        {"source_id": "m.eml", "pass_no": 1, "prompt_version": "p", "facts": [[v1, "m1"]]},
        {"source_id": "m.eml", "pass_no": 2, "prompt_version": "p", "facts": [[v2, "m1"]]},
    ]

    build = ledger_pipeline.record_and_detect(
        extractions, {"m.eml": "h3"}, ledger_dir=e, model_name="m", now=NOW1
    )

    row_choice = claim_row(build, "attribute|decision|power source|choice")
    row_value = claim_row(build, "attribute|decision|power source|value")
    assert row_choice["group_id"] is not None
    assert row_choice["group_id"] == row_value["group_id"]