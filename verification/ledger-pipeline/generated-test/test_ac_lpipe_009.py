# hotdocs-criterion: sha256:8c060db3b27b6d997209e0113757e6dd5258ac343a7f3b729145ca2f1e67ab0e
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


def make_extractions():
    c2 = make_fact("2000", "march.eml")
    c1 = make_fact("1000", "january.eml")
    return [
        {"source_id": "march.eml", "pass_no": 1, "prompt_version": "p", "facts": [[c2, "m1"]]},
        {"source_id": "january.eml", "pass_no": 1, "prompt_version": "p", "facts": [[c1, "j1"]]},
    ]


PARTICIPANTS = [
    {"participant_id": "ann@a.org", "display_name": "Ann Lee", "email": "ann@a.org", "handle": None},
    {"participant_id": "ann@b.org", "display_name": "Ann Lee", "email": "ann@b.org", "handle": None},
    {"participant_id": "bo@a.org", "display_name": "Bo", "email": "bo@a.org", "handle": None},
]

CURRENT = {"march.eml": "h1", "january.eml": "h2"}


def make_said(j1_speaker):
    return {
        "march.eml": {"m1": ["2024-03-04T10:00:00Z", "time", "ann@a.org"]},
        "january.eml": {"j1": ["2024-01-15T09:00:00Z", "time", j1_speaker]},
    }


def run(d, said):
    kwargs = dict(
        ledger_dir=str(d),
        model_name="m",
        now="2026-12-20T11:00:00Z",
        participants=PARTICIPANTS,
    )
    if said is not None:
        kwargs["said"] = said
    return ledger_pipeline.record_and_detect(make_extractions(), dict(CURRENT), **kwargs)


def batch_rows(build, entity):
    for batch in field(build, "batches"):
        if field(batch, "entity") == entity:
            columns = list(field(batch, "columns"))
            return [dict(zip(columns, row)) for row in field(batch, "rows")]
    raise AssertionError("no batch for " + repr(entity))


def claim_row(build):
    rows = [r for r in batch_rows(build, "claim") if r["claim_key"] == KEY]
    assert len(rows) == 1, rows
    return rows[0]


def test_ac_lpipe_009_same_party_one_speaker(tmp_path):
    d = tmp_path / "d1"
    d.mkdir()
    build = run(d, make_said("ann@b.org"))
    assert claim_row(build)["current_value"] == "2000"
    assert field(build, "open") == 0
    assert field(build, "accepted") == 1
    superseded = [r for r in batch_rows(build, "discrepancy") if r["kind"] == "superseded"]
    assert len(superseded) == 1, superseded
    assert superseded[0]["suggested_check"].startswith(
        "Ann Lee gave 2000 on 2024-03-04, after 1000 on 2024-01-15"
    ), superseded[0]["suggested_check"]


def test_ac_lpipe_009_other_speaker_conflicts(tmp_path):
    d = tmp_path / "d2"
    d.mkdir()
    build = run(d, make_said("bo@a.org"))
    assert claim_row(build)["current_value"] == "2000"
    assert field(build, "open") == 1
    assert dict(field(build, "open_by_kind")) == {"value_conflict": 1}


def test_ac_lpipe_009_without_said_conflicts(tmp_path):
    d = tmp_path / "d3"
    d.mkdir()
    build = run(d, None)
    assert claim_row(build)["current_value"] == "1000"
    assert field(build, "open") == 1
    assert dict(field(build, "open_by_kind")) == {"value_conflict": 1}