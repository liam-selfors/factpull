# hotdocs-criterion: sha256:5c44cb16fb5b8ba1c03fe74869d06c294728d86acd9c14a4135a64d129bc9627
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


def run(ledger_dir, said):
    kwargs = dict(
        ledger_dir=str(ledger_dir),
        model_name="m",
        now="2026-12-20T11:00:00Z",
        participants=participants(),
    )
    if said is not None:
        kwargs["said"] = said
    return ledger_pipeline.record_and_detect(extractions(), dict(CURRENT), **kwargs)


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


def test_ac_lpipe_009_speaker_replaced_by_party(tmp_path):
    # Ann writes from two addresses joined into one party.
    said = {
        "march.eml": {"m1": ["2024-03-04T10:00:00Z", "time", "ann@a.org"]},
        "january.eml": {"j1": ["2024-01-15T09:00:00Z", "time", "ann@b.org"]},
    }
    d1 = tmp_path / "ledger1"
    d1.mkdir()
    build = run(d1, said)
    assert claim_row(build)["current_value"] == "2000"
    assert field(build, "open") == 0
    assert field(build, "accepted") == 1
    superseded = [r for r in batch_rows(build, "discrepancy") if r["kind"] == "superseded"]
    assert len(superseded) == 1, superseded
    assert superseded[0]["suggested_check"].startswith(
        "Ann Lee gave 2000 on 2024-03-04, after 1000 on 2024-01-15"
    ), superseded[0]["suggested_check"]

    # A different speaker for j1: a rival statement, so a value conflict.
    said2 = {
        "march.eml": {"m1": ["2024-03-04T10:00:00Z", "time", "ann@a.org"]},
        "january.eml": {"j1": ["2024-01-15T09:00:00Z", "time", "bo@a.org"]},
    }
    d2 = tmp_path / "ledger2"
    d2.mkdir()
    build2 = run(d2, said2)
    assert claim_row(build2)["current_value"] == "2000"
    assert field(build2, "open") == 1
    assert dict(field(build2, "open_by_kind")) == {"value_conflict": 1}

    # Without said: undated, two source values, ties to the smallest.
    d3 = tmp_path / "ledger3"
    d3.mkdir()
    build3 = run(d3, None)
    assert claim_row(build3)["current_value"] == "1000"
    assert field(build3, "open") == 1
    assert dict(field(build3, "open_by_kind")) == {"value_conflict": 1}