# hotdocs-criterion: sha256:8f40625c5551b04562ed0820d73d369255b208194e8e90dbb2e42a9948c118fb
"""AC-LPIPE-009: record_and_detect passes `said` unchanged to detect (R-LPIPE-004)."""

import ledger_pipeline


CLAIM_KEY = "attribute|project|alpha|cost"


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
SAID = {
    "march.eml": {"m1": ["2024-03-04T10:00:00Z", "time"]},
    "january.eml": {"j1": ["2024-01-15T09:00:00Z", "time"]},
}


def claim_row(build):
    batches = field(build, "batches")
    claim_batches = [b for b in batches if field(b, "entity") == "claim"]
    assert len(claim_batches) == 1
    batch = claim_batches[0]
    columns = list(field(batch, "columns"))
    key_i = columns.index("claim_key")
    rows = [r for r in field(batch, "rows") if r[key_i] == CLAIM_KEY]
    assert len(rows) == 1
    return dict(zip(columns, rows[0]))


def run(tmp_path, name, said):
    ledger_dir = tmp_path / name
    ledger_dir.mkdir()
    repo_root = tmp_path / ("repo_" + name)
    repo_root.mkdir()
    kwargs = dict(
        ledger_dir=str(ledger_dir),
        model_name="m",
        now="2026-12-20T11:00:00Z",
        repo_root=str(repo_root),
    )
    if said is not None:
        kwargs["said"] = said
    return ledger_pipeline.record_and_detect(make_extractions(), dict(CURRENT), **kwargs)


def test_said_reaches_detect_newest_statement_wins(tmp_path):
    build = run(tmp_path, "with_said", SAID)
    row = claim_row(build)
    assert row["current_value"] == "2000"
    assert field(build, "open") == 0
    assert field(build, "accepted") == 1


def test_without_said_values_conflict(tmp_path):
    build = run(tmp_path, "without_said", None)
    row = claim_row(build)
    assert row["current_value"] == "1000"
    assert field(build, "open") == 1
    assert dict(field(build, "open_by_kind")) == {"value_conflict": 1}