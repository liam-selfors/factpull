# hotdocs-criterion: sha256:48d7407d86ba952d8b60981d34ea988442ed4207582736bc25d5c5df63b6ac6f
import os

import ledger_pipeline


KEY = "attribute|project|alpha|cost"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_fact(value, source_id):
    return {
        "kind": "attribute",
        "entity_type": "project",
        "entity_name": "Alpha",
        "attribute": "cost",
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


def extractions():
    c2 = make_fact("2000", "march.eml")
    c1 = make_fact("1000", "january.eml")
    return [
        {"source_id": "march.eml", "pass_no": 1, "prompt_version": "p", "facts": [[c2, "m1"]]},
        {"source_id": "january.eml", "pass_no": 1, "prompt_version": "p", "facts": [[c1, "j1"]]},
    ]


def participants():
    return [
        {"participant_id": "ann@a.org", "display_name": "Ann Lee", "email": "ann@a.org", "handle": None},
        {"participant_id": "ann@b.org", "display_name": "Ann Lee", "email": "ann@b.org", "handle": None},
        {"participant_id": "bo@a.org", "display_name": "Bo", "email": "bo@a.org", "handle": None},
    ]


CURRENT = {"march.eml": "h1", "january.eml": "h2"}


def run(tmp_path, name, said):
    d = os.path.join(str(tmp_path), name, "ledger")
    os.makedirs(d)
    repo_root = os.path.join(str(tmp_path), name, "repo")
    os.makedirs(repo_root)
    kwargs = dict(
        ledger_dir=d,
        model_name="m",
        now="2026-12-20T11:00:00Z",
        participants=participants(),
        repo_root=repo_root,
    )
    if said is not None:
        kwargs["said"] = said
    return ledger_pipeline.record_and_detect(extractions(), dict(CURRENT), **kwargs)


def batch_rows(build, entity):
    for batch in field(build, "batches"):
        if field(batch, "entity") == entity:
            columns = list(field(batch, "columns"))
            return [dict(zip(columns, row)) for row in field(batch, "rows")]
    raise AssertionError("no batch for " + entity)


def claim_row(build):
    rows = [r for r in batch_rows(build, "claim") if r["claim_key"] == KEY]
    assert len(rows) == 1, rows
    return rows[0]


def said_with(j1_speaker):
    return {
        "march.eml": {"m1": ["2024-03-04T10:00:00Z", "time", "ann@a.org"]},
        "january.eml": {"j1": ["2024-01-15T09:00:00Z", "time", j1_speaker]},
    }


def test_same_party_two_addresses_is_one_speaker(tmp_path):
    build = run(tmp_path, "one", said_with("ann@b.org"))
    assert claim_row(build)["current_value"] == "2000"
    assert field(build, "open") == 0
    assert field(build, "accepted") == 1
    superseded = [r for r in batch_rows(build, "discrepancy") if r["kind"] == "superseded"]
    assert len(superseded) == 1, superseded
    assert superseded[0]["suggested_check"].startswith(
        "Ann Lee gave 2000 on 2024-03-04, after 1000 on 2024-01-15"
    ), superseded[0]["suggested_check"]


def test_different_party_speaker_is_value_conflict(tmp_path):
    build = run(tmp_path, "two", said_with("bo@a.org"))
    assert claim_row(build)["current_value"] == "2000"
    assert field(build, "open") == 1
    assert dict(field(build, "open_by_kind")) == {"value_conflict": 1}


def test_without_said_is_value_conflict(tmp_path):
    build = run(tmp_path, "three", None)
    assert claim_row(build)["current_value"] == "1000"
    assert field(build, "open") == 1
    assert dict(field(build, "open_by_kind")) == {"value_conflict": 1}