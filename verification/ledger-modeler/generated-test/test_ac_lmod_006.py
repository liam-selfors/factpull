# hotdocs-criterion: sha256:76df4109829638136e52007b86975bdf1a5b8a5451374bed94ecd6d180d0a356
import types

import ledger_modeler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _location(start, end):
    return {"row": None, "column": None, "pointer": None, "start": start, "end": end, "page": None}


def _evidence(start, end, quote):
    return {"source_id": "s", "location": _location(start, end), "quote": quote, "confidence": 0.9}


def _entity_fact(name, start, end, quote):
    return {
        "kind": "entity",
        "entity_type": "answer",
        "entity_name": name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": _evidence(start, end, quote),
    }


def _relationship_fact(name, start, end, quote):
    return {
        "kind": "relationship",
        "entity_type": "answer",
        "entity_name": name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": "answer",
        "target_name": "q",
        "relation": "answers",
        "evidence": _evidence(start, end, quote),
    }


def _run(run_id, started_at):
    return {
        "run_id": run_id,
        "kind": "extract",
        "source_id": "s",
        "content_hash": "0" * 64,
        "model": "m",
        "prompt_version": "p1",
        "pass_no": 1,
        "output_digest": "d",
        "started_at": started_at,
    }


def _claim(claim_key, kind, subject):
    return types.SimpleNamespace(
        claim_key=claim_key,
        kind=kind,
        entity_type="answer",
        entity_name="use nohup or tmux",
        subject=subject,
        target_name=None,
        current_value="true",
        support=2,
        runs=2,
        first_seen="2026-12-09T10:00:00Z",
        last_seen="2026-12-09T11:00:00Z",
    )


def _batch(batches, name):
    for b in batches:
        if field(b, "entity") == name:
            return b
    raise AssertionError("no batch for " + name)


def _column(batch, column):
    cols = list(field(batch, "columns"))
    i = cols.index(column)
    return [row[i] for row in field(batch, "rows")]


def test_ac_lmod_006_joined_wordings_kept(tmp_path):
    ledger = types.SimpleNamespace(
        runs=[_run("r1", "2026-12-09T10:00:00Z"), _run("r2", "2026-12-09T11:00:00Z")],
        events=[],
        observations=[
            {
                "observation_id": "q1",
                "run_id": "r1",
                "claim_key": "e|n",
                "fact": _entity_fact("use nohup or tmux", 0, 10, "use nohup"),
                "message_id": None,
                "claim_id": "c1",
            },
            {
                "observation_id": "q2",
                "run_id": "r2",
                "claim_key": "e|n",
                "fact": _entity_fact("Use  tmux", 40, 50, "I would use tmux"),
                "message_id": None,
                "claim_id": "c1",
            },
            {
                "observation_id": "q3",
                "run_id": "r2",
                "claim_key": "e|n",
                "fact": _entity_fact("use tmux", 60, 70, "tmux then"),
                "message_id": None,
                "claim_id": "c1",
            },
            {
                "observation_id": "q4",
                "run_id": "r1",
                "claim_key": "r|n",
                "fact": _relationship_fact("use nohup or tmux", 0, 10, "use nohup"),
                "message_id": None,
            },
        ],
    )
    detection = types.SimpleNamespace(
        claims=[_claim("e|n", "entity", None), _claim("r|n", "relationship", "answers")],
        values=[
            types.SimpleNamespace(
                claim_key="e|n",
                value="true",
                observations=3,
                first_seen="2026-12-09T10:00:00Z",
                last_seen="2026-12-09T11:00:00Z",
            )
        ],
        discrepancies=[],
    )
    joins = [
        {"observation_id": "q2", "claim_id": "c1", "claim_key": "e|n", "rule": "match", "matched": "q1"},
        {"observation_id": "q3", "claim_id": "c1", "claim_key": "e|n", "rule": "key", "matched": "q2"},
        {"observation_id": "zz", "claim_id": "c1", "claim_key": "e|n", "rule": "match", "matched": "q1"},
    ]

    result = ledger_modeler.model_ledger(ledger, detection, joins=joins, repo_root=str(tmp_path))
    _model, batches = result
    batches = list(batches)

    assert _column(_batch(batches, "claim"), "claim_id") == ["c1", None]
    assert _column(_batch(batches, "observation"), "claim_id") == ["c1", "c1", "c1", None]

    cv = _batch(batches, "claim_value")
    cv_cols = list(field(cv, "columns"))
    order = ["claim_key", "value", "observations", "first_seen", "last_seen"]
    cv_rows = [[row[cv_cols.index(c)] for c in order] for row in field(cv, "rows")]
    assert cv_rows == [
        ["e|n", "use nohup or tmux", "1", "2026-12-09T10:00:00Z", "2026-12-09T10:00:00Z"],
        ["e|n", "Use  tmux", "2", "2026-12-09T11:00:00Z", "2026-12-09T11:00:00Z"],
        ["r|n", "use nohup or tmux", "1", "2026-12-09T10:00:00Z", "2026-12-09T10:00:00Z"],
    ]

    cj = _batch(batches, "claim_join")
    cj_cols = list(field(cj, "columns"))
    cj_order = [
        "observation_id",
        "matched_observation_id",
        "claim_id",
        "claim_key",
        "wording",
        "matched_wording",
        "quote",
        "matched_quote",
    ]
    cj_rows = [[row[cj_cols.index(c)] for c in cj_order] for row in field(cj, "rows")]
    assert cj_rows == [
        ["q2", "q1", "c1", "e|n", "Use  tmux", "use nohup or tmux", "I would use tmux", "use nohup"]
    ]