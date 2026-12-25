# hotdocs-criterion: sha256:980e876da1112e684fa1a0f393556c0a54a43ec800acbde522de7d171a57d237
import ledger_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


KEY = "attribute|project|alpha|cost"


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


def run(ledger_dir, repo_root, said):
    kwargs = dict(
        ledger_dir=str(ledger_dir),
        model_name="m",
        now="2026-12-20T11:00:00Z",
        participants=PARTICIPANTS,
        repo_root=str(repo_root),
    )
    if said is not None:
        kwargs["said"] = said
    return ledger_pipeline.record_and_detect(make_extractions(), dict(CURRENT), **kwargs)


def batch_named(build, name):
    for b in field(build, "batches"):
        if field(b, "entity") == name:
            return b
    raise AssertionError("no batch " + name)


def rows_as_dicts(batch):
    cols = list(field(batch, "columns"))
    return [dict(zip(cols, row)) for row in field(batch, "rows")]


def claim_current_value(build):
    rows = [r for r in rows_as_dicts(batch_named(build, "claim")) if r["claim_key"] == KEY]
    assert len(rows) == 1, rows
    return rows[0]["current_value"]


def test_ac_lpipe_009(tmp_path):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    # Scenario 1: Ann's two addresses are one party
    d1 = tmp_path / "ledger1"
    d1.mkdir()
    said1 = {
        "march.eml": {"m1": ["2024-03-04T10:00:00Z", "time", "ann@a.org"]},
        "january.eml": {"j1": ["2024-01-15T09:00:00Z", "time", "ann@b.org"]},
    }
    b1 = run(d1, repo_root, said1)
    assert claim_current_value(b1) == "2000"
    assert field(b1, "open") == 0
    assert field(b1, "accepted") == 1
    sup = [r for r in rows_as_dicts(batch_named(b1, "discrepancy")) if r["kind"] == "superseded"]
    assert len(sup) == 1, sup
    assert sup[0]["suggested_check"].startswith(
        "Ann Lee gave 2000 on 2024-03-04, after 1000 on 2024-01-15"
    ), sup[0]["suggested_check"]

    # Scenario 2: different speaker for j1
    d2 = tmp_path / "ledger2"
    d2.mkdir()
    said2 = {
        "march.eml": {"m1": ["2024-03-04T10:00:00Z", "time", "ann@a.org"]},
        "january.eml": {"j1": ["2024-01-15T09:00:00Z", "time", "bo@a.org"]},
    }
    b2 = run(d2, repo_root, said2)
    assert claim_current_value(b2) == "2000"
    assert field(b2, "open") == 1
    assert dict(field(b2, "open_by_kind")) == {"value_conflict": 1}

    # Scenario 3: without said
    d3 = tmp_path / "ledger3"
    d3.mkdir()
    b3 = run(d3, repo_root, None)
    assert claim_current_value(b3) == "1000"
    assert field(b3, "open") == 1
    assert dict(field(b3, "open_by_kind")) == {"value_conflict": 1}