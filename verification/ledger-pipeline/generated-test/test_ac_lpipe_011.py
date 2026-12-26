# hotdocs-criterion: sha256:cbdf03e8a7097c7efe79e4ba49af834c5c5c5eebe2236a254d5668d6c40485ca
import hashlib
import json

import ledger_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _run_id(source_id, content_hash, model, prompt_version, pass_no, digest):
    return _sha16("|".join([source_id, content_hash, model, prompt_version, str(pass_no), digest]))


def _observation_id(run_id, fact):
    return _sha16(run_id + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


def _claim_id(observation_id):
    return _sha16("claim|" + observation_id)


def _fact(entity_type, entity_name, attribute, value, source_id):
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


def _expected_claim_id(extraction, content_hash, model_name):
    digest = ledger_pipeline.output_digest(extraction["facts"])
    rid = _run_id(extraction["source_id"], content_hash, model_name, extraction["prompt_version"],
                  extraction["pass_no"], digest)
    fact = extraction["facts"][0][0]
    return _claim_id(_observation_id(rid, fact))


def _read_jsonl(path):
    out = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                out.append(json.loads(line))
    return out


def _batch(build, entity):
    batches = [b for b in field(build, "batches") if field(b, "entity") == entity]
    assert len(batches) == 1, "expected exactly one " + entity + " batch"
    return batches[0]


def _rows_as_dicts(batch):
    columns = list(field(batch, "columns"))
    return [dict(zip(columns, row)) for row in field(batch, "rows")]


def _claim_rows(build, claim_key):
    return [r for r in _rows_as_dicts(_batch(build, "claim")) if r["claim_key"] == claim_key]


KEY = "attribute|project|alpha|cost"


def test_ac_lpipe_011_group_names_and_vetoes(tmp_path):
    a1 = _fact("project", "Alpha", "cost", "1000", "a.eml")
    b1 = _fact("project", "Alpha", "cost", "1000", "b.eml")
    extractions = [
        {"source_id": "a.eml", "pass_no": 1, "prompt_version": "p", "facts": [[a1, "m1"]]},
        {"source_id": "b.eml", "pass_no": 1, "prompt_version": "p", "facts": [[b1, "m2"]]},
    ]
    current = {"a.eml": "h1", "b.eml": "h2"}
    d = tmp_path / "d"
    d.mkdir()
    repo_root = str(tmp_path)

    build = ledger_pipeline.record_and_detect(extractions, current, ledger_dir=str(d), model_name="m",
                                              now="2026-12-20T11:00:00Z", repo_root=repo_root)

    id_a = _expected_claim_id(extractions[0], "h1", "m")
    id_b = _expected_claim_id(extractions[1], "h2", "m")
    assert id_a != id_b

    # claims.jsonl registers two claim IDs for the key, one per source, the first for a.eml
    records = _read_jsonl(d / "claims.jsonl")
    ids_for_key = []
    for rec in records:
        if rec["claim_key"] == KEY and rec["claim_id"] not in ids_for_key:
            ids_for_key.append(rec["claim_id"])
    assert ids_for_key == [id_a, id_b]

    # claim row: claim_id and group_id both the first ID
    rows = _claim_rows(build, KEY)
    assert len(rows) == 1
    assert rows[0]["claim_id"] == id_a
    assert rows[0]["group_id"] == id_a

    # groups.jsonl: exactly one line naming the second ID by the first
    groups_path = d / "groups.jsonl"
    groups_text = groups_path.read_text(encoding="utf-8")
    lines = [ln for ln in groups_text.split("\n") if ln.strip()]
    assert len(lines) == 1
    assert json.loads(lines[0]) == {"claim_id": id_b, "group": id_a, "at": "2026-12-20T11:00:00Z"}

    # claim_veto batch has no rows
    assert list(field(_batch(build, "claim_veto"), "rows")) == []

    # same call again, later
    groups_bytes = groups_path.read_bytes()
    build2 = ledger_pipeline.record_and_detect(extractions, current, ledger_dir=str(d), model_name="m",
                                               now="2026-12-20T12:00:00Z", repo_root=repo_root)
    assert groups_path.read_bytes() == groups_bytes
    rows2 = _claim_rows(build2, KEY)
    assert len(rows2) == 1
    assert rows2[0]["group_id"] == id_a


def test_ac_lpipe_011_joined_id_keys_share_group(tmp_path):
    v1 = _fact("decision", "Power source", "choice", "battery", "m.eml")
    v2 = _fact("decision", "Power source", "value", "battery", "m.eml")
    extractions = [
        {"source_id": "m.eml", "pass_no": 1, "prompt_version": "p", "facts": [[v1, "m1"]]},
        {"source_id": "m.eml", "pass_no": 2, "prompt_version": "p", "facts": [[v2, "m1"]]},
    ]
    current = {"m.eml": "h1"}
    e = tmp_path / "e"
    e.mkdir()

    build = ledger_pipeline.record_and_detect(extractions, current, ledger_dir=str(e), model_name="m",
                                              now="2026-12-20T11:00:00Z", repo_root=str(tmp_path))

    first_id = _expected_claim_id(extractions[0], "h1", "m")
    keys = ["attribute|decision|power source|choice", "attribute|decision|power source|value"]

    # Both facts were registered under one claim ID.
    records = _read_jsonl(e / "claims.jsonl")
    assert {rec["claim_id"] for rec in records} == {first_id}

    # The claim rows for the two keys (the rows holding each fact's claim) share one group_id.
    group_ids = set()
    found = 0
    for key in keys:
        for row in _claim_rows(build, key):
            found += 1
            group_ids.add(row["group_id"])
    fact_claims = field(build, "fact_claims")
    for per_extraction in fact_claims:
        for claim_key in per_extraction:
            rows = _claim_rows(build, claim_key)
            assert len(rows) == 1
            found += 1
            group_ids.add(rows[0]["group_id"])
    assert found >= 1
    assert len(group_ids) == 1
    assert group_ids == {first_id}