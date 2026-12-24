# hotdocs-criterion: sha256:6c26efb347844b054d3209a5a23007e5de89ccad0fa1ce5172ce051f1349abaa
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


def run(ledger_dir, said):
    kwargs = dict(
        ledger_dir=str(ledger_dir),
        model_name="m",
        now="2026-12-20T11:00:00Z",
        participants=participants(),
    )
    if said is not None:
        kwargs["said"] = said
    return ledger_pipeline.record_and_detect(
        extractions(), {"march.eml": "h1", "january.eml": "h2"}, **kwargs
    )


def claim_current_value(build):
    batches = field(build, "batches")
    claim_batches = [b for b in batches if field(b, "entity") == "claim"]
    assert len(claim_batches) == 1
    batch = claim_batches[0]
    columns = list(field(batch, "columns"))
    ki = columns.index("claim_key")
    vi = columns.index("current_value")
    rows = [r for r in field(batch, "rows") if r[ki] == KEY]
    assert len(rows) == 1, rows
    return rows[0][vi]


def said_with(j1_speaker):
    return {
        "march.eml": {"m1": ["2024-03-04T10:00:00Z", "time", "ann@a.org"]},
        "january.eml": {"j1": ["2024-01-15T09:00:00Z", "time", j1_speaker]},
    }


def test_same_party_two_addresses_is_one_speaker(tmp_path):
    d = tmp_path / "ledger1"
    d.mkdir()
    build = run(d, said_with("ann@b.org"))
    assert claim_current_value(build) == "2000"
    assert field(build, "open") == 0
    assert field(build, "accepted") == 1


def test_different_party_gives_value_conflict(tmp_path):
    d = tmp_path / "ledger2"
    d.mkdir()
    build = run(d, said_with("bo@a.org"))
    assert claim_current_value(build) == "2000"
    assert field(build, "open") == 1
    assert dict(field(build, "open_by_kind")) == {"value_conflict": 1}


def test_without_said_gives_value_conflict(tmp_path):
    d = tmp_path / "ledger3"
    d.mkdir()
    build = run(d, None)
    assert claim_current_value(build) == "1000"
    assert field(build, "open") == 1
    assert dict(field(build, "open_by_kind")) == {"value_conflict": 1}