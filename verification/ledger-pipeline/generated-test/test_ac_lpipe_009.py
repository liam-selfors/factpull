# hotdocs-criterion: sha256:40c8e45d653996cf0e390cab473c371e0890fa32dcae3fd2b8f424269bc4a034
import ledger_pipeline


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


CURRENT = {"march.eml": "h1", "january.eml": "h2"}
KEY = "attribute|project|alpha|cost"


def claim_row(build):
    batches = field(build, "batches")
    claim_batches = [b for b in batches if field(b, "entity") == "claim"]
    assert len(claim_batches) == 1
    batch = claim_batches[0]
    columns = list(field(batch, "columns"))
    rows = list(field(batch, "rows"))
    key_i = columns.index("claim_key")
    matching = [r for r in rows if r[key_i] == KEY]
    assert len(matching) == 1, rows
    return dict(zip(columns, matching[0]))


def test_ac_lpipe_009_said_passed_to_detect(tmp_path):
    root = tmp_path / "root"
    root.mkdir()

    d1 = tmp_path / "ledger1"
    d1.mkdir()
    build = ledger_pipeline.record_and_detect(
        make_extractions(),
        dict(CURRENT),
        ledger_dir=str(d1),
        model_name="m",
        now="2026-12-20T11:00:00Z",
        said={
            "march.eml": {"m1": ["2024-03-04T10:00:00Z", "time"]},
            "january.eml": {"j1": ["2024-01-15T09:00:00Z", "time"]},
        },
        repo_root=str(root),
    )
    row = claim_row(build)
    assert row["current_value"] == "2000"
    assert field(build, "open") == 0
    assert field(build, "accepted") == 1

    d2 = tmp_path / "ledger2"
    d2.mkdir()
    build2 = ledger_pipeline.record_and_detect(
        make_extractions(),
        dict(CURRENT),
        ledger_dir=str(d2),
        model_name="m",
        now="2026-12-20T11:00:00Z",
        repo_root=str(root),
    )
    row2 = claim_row(build2)
    assert row2["current_value"] == "1000"
    assert field(build2, "open") == 1
    assert dict(field(build2, "open_by_kind")) == {"value_conflict": 1}