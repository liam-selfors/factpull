# hotdocs-criterion: sha256:0f81325d8d8fa11af60278abbe246cef5c8ee003ed8b9e107d530cceaa4ca71f
import types

import ledger_modeler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _run():
    return {
        "run_id": "r1",
        "kind": "extract",
        "source_id": "sources/memo.md",
        "content_hash": "0" * 64,
        "model": "m1",
        "prompt_version": "p1",
        "pass_no": 1,
        "output_digest": "d1",
        "started_at": "2026-01-01T00:00:00Z",
    }


def _location(start, end):
    return {"row": None, "column": None, "pointer": None, "start": start, "end": end, "page": None}


def _fact(attribute, value, location, quote, confidence):
    return {
        "kind": "attribute",
        "entity_type": "contract",
        "entity_name": "Alder",
        "attribute": attribute,
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": "sources/memo.md",
            "location": location,
            "quote": quote,
            "confidence": confidence,
        },
    }


def _claim(claim_key, entered):
    return types.SimpleNamespace(
        claim_key=claim_key,
        kind="attribute",
        entity_type="contract",
        entity_name="Alder",
        subject=None,
        target_name=None,
        current_value=None,
        support=1,
        runs=1,
        first_seen="2026-01-01T00:00:00Z",
        last_seen="2026-01-01T00:00:00Z",
        entered=entered,
    )


def _batch(batches, name):
    for b in batches:
        if field(b, "entity") == name:
            return b
    raise AssertionError("no batch named " + repr(name))


def _cell(batch, row, column):
    columns = list(field(batch, "columns"))
    return row[columns.index(column)]


def test_ac_lmod_007(tmp_path):
    ob = {
        "observation_id": "ob",
        "run_id": "r1",
        "claim_key": "a|x",
        "fact": _fact("value", "1000", _location(0, 5), "The Alder contract is 10,000.", 0.9),
        "message_id": None,
        "claim_id": "c1",
        "stated_value": "10000",
        "correction_id": "x1",
    }
    om = {
        "observation_id": "om",
        "run_id": "r1",
        "claim_key": "a|y",
        "fact": _fact("phase_two_value", "1500", None, "and 1,500 for phase two", 1.0),
        "message_id": None,
        "entered_by": "person:liam",
        "correction_id": "x3",
    }
    ledger = types.SimpleNamespace(runs=[_run()], observations=[ob, om], events=[])
    detection = types.SimpleNamespace(
        claims=[_claim("a|x", 0), _claim("a|y", 1)],
        values=[],
        discrepancies=[],
    )

    model, batches = ledger_modeler.model_ledger(ledger, detection, repo_root=str(tmp_path))

    obs_batch = _batch(batches, "observation")
    rows = list(field(obs_batch, "rows"))
    assert len(rows) == 2
    by_id = {_cell(obs_batch, r, "observation_id"): r for r in rows}
    r_ob = by_id["ob"]
    r_om = by_id["om"]

    def cells(r):
        return (
            _cell(obs_batch, r, "value"),
            _cell(obs_batch, r, "stated_value"),
            _cell(obs_batch, r, "correction_id"),
            _cell(obs_batch, r, "entered_by"),
        )

    assert cells(r_ob) == ("1000", "10000", "x1", None)
    assert cells(r_om) == ("1500", None, "x3", "person:liam")
    assert _cell(obs_batch, r_om, "location") == "entered by person:liam"

    claim_batch = _batch(batches, "claim")
    claim_rows = list(field(claim_batch, "rows"))
    assert [_cell(claim_batch, r, "claim_key") for r in claim_rows] == ["a|x", "a|y"]
    assert [_cell(claim_batch, r, "entered") for r in claim_rows] == ["0", "1"]