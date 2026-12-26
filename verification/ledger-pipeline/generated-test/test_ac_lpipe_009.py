# hotdocs-criterion: sha256:06297e3e2b44f1e174fd53942be04693912dd22576a9140a6a100335fe824f8e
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


def make_participants():
    return [
        {"participant_id": "ann@a.org", "display_name": "Ann Lee", "email": "ann@a.org", "handle": None},
        {"participant_id": "ann@b.org", "display_name": "Ann Lee", "email": "ann@b.org", "handle": None},
        {"participant_id": "bo@a.org", "display_name": "Bo", "email": "bo@a.org", "handle": None},
    ]


CURRENT = {"march.eml": "h1", "january.eml": "h2"}
NOW = "2026-12-20T11:00:00Z"


def run(ledger_dir, said):
    kwargs = dict(
        ledger_dir=str(ledger_dir),
        model_name="m",
        now=NOW,
        participants=make_participants(),
    )
    if said is not None:
        kwargs["said"] = said
    return ledger_pipeline.record_and_detect(make_extractions(), dict(CURRENT), **kwargs)


def batch_named(build, name):
    for batch in field(build, "batches"):
        if field(batch, "entity") == name:
            return batch
    raise AssertionError("no batch named " + repr(name))


def rows_as_dicts(batch):
    columns = list(field(batch, "columns"))
    return [dict(zip(columns, row)) for row in field(batch, "rows")]


def claim_row(build):
    rows = [r for r in rows_as_dicts(batch_named(build, "claim")) if r["claim_key"] == KEY]
    assert len(rows) == 1, rows
    return rows[0]


def test_ac_lpipe_009_said_speakers_are_parties(tmp_path):
    # Same person, two joined addresses: one speaker changed the value.
    d1 = tmp_path / "ledger1"
    said = {
        "march.eml": {"m1": ["2024-03-04T10:00:00Z", "time", "ann@a.org"]},
        "january.eml": {"j1": ["2024-01-15T09:00:00Z", "time", "ann@b.org"]},
    }
    build = run(d1, said)
    assert claim_row(build)["current_value"] == "2000"
    assert field(build, "open") == 0
    assert field(build, "accepted") == 1
    superseded = [r for r in rows_as_dicts(batch_named(build, "discrepancy")) if r["kind"] == "superseded"]
    assert len(superseded) == 1, superseded
    assert superseded[0]["suggested_check"].startswith(
        "Ann Lee gave 2000 on 2024-03-04, after 1000 on 2024-01-15"
    ), superseded[0]["suggested_check"]

    # Different people: a value conflict.
    d2 = tmp_path / "ledger2"
    said2 = {
        "march.eml": {"m1": ["2024-03-04T10:00:00Z", "time", "ann@a.org"]},
        "january.eml": {"j1": ["2024-01-15T09:00:00Z", "time", "bo@a.org"]},
    }
    build2 = run(d2, said2)
    assert claim_row(build2)["current_value"] == "2000"
    assert field(build2, "open") == 1
    assert dict(field(build2, "open_by_kind")) == {"value_conflict": 1}

    # No said times at all.
    d3 = tmp_path / "ledger3"
    build3 = run(d3, None)
    assert claim_row(build3)["current_value"] == "1000"
    assert field(build3, "open") == 1
    assert dict(field(build3, "open_by_kind")) == {"value_conflict": 1}