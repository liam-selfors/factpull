# hotdocs-criterion: sha256:aee2cd48cf01db350454ca663fde8259ddfad20988d3acc7e89d81b7c6b69cf1
import types

import ledger_modeler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


R1_AT = "2026-12-09T10:00:00Z"
R2_AT = "2026-12-09T11:00:00Z"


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


def _fact(kind, entity_name, start, end, quote, relation=None, target_type=None, target_name=None):
    return {
        "kind": kind,
        "entity_type": "answer",
        "entity_name": entity_name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": target_type,
        "target_name": target_name,
        "relation": relation,
        "evidence": {
            "source_id": "s",
            "location": {
                "row": None,
                "column": None,
                "pointer": None,
                "start": start,
                "end": end,
                "page": None,
            },
            "quote": quote,
            "confidence": 0.9,
        },
    }


def _ledger():
    q1 = {
        "observation_id": "q1",
        "run_id": "r1",
        "claim_key": "e|n",
        "fact": _fact("entity", "use nohup or tmux", 0, 10, "use nohup"),
        "message_id": None,
        "claim_id": "c1",
        "group_id": "g1",
    }
    q2 = {
        "observation_id": "q2",
        "run_id": "r2",
        "claim_key": "e|n",
        "fact": _fact("entity", "Use  tmux", 40, 50, "I would use tmux"),
        "message_id": None,
        "claim_id": "c1",
    }
    q3 = {
        "observation_id": "q3",
        "run_id": "r2",
        "claim_key": "e|n",
        "fact": _fact("entity", "use tmux", 60, 70, "tmux then"),
        "message_id": None,
        "claim_id": "c1",
    }
    q4 = {
        "observation_id": "q4",
        "run_id": "r1",
        "claim_key": "r|n",
        "fact": _fact(
            "relationship",
            "use nohup or tmux",
            0,
            10,
            "use nohup",
            relation="answers",
            target_type="answer",
            target_name="q",
        ),
        "message_id": None,
    }
    return types.SimpleNamespace(
        runs=[_run("r1", R1_AT), _run("r2", R2_AT)],
        observations=[q1, q2, q3, q4],
        events=[],
    )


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
        first_seen=R1_AT,
        last_seen=R2_AT,
    )


def _detection():
    return types.SimpleNamespace(
        claims=[_claim("e|n", "entity", None), _claim("r|n", "relationship", "answers")],
        values=[
            types.SimpleNamespace(
                claim_key="e|n",
                value="true",
                observations=3,
                first_seen=R1_AT,
                last_seen=R2_AT,
            )
        ],
        discrepancies=[],
    )


JOINS = [
    {"observation_id": "q2", "claim_id": "c1", "claim_key": "e|n", "rule": "match", "matched": "q1"},
    {"observation_id": "q3", "claim_id": "c1", "claim_key": "e|n", "rule": "key", "matched": "q2"},
    {"observation_id": "zz", "claim_id": "c1", "claim_key": "e|n", "rule": "match", "matched": "q1"},
]


def _batch(batches, name):
    found = [b for b in batches if field(b, "entity") == name]
    assert len(found) == 1, name
    return found[0]


def _column(batch, name):
    columns = list(field(batch, "columns"))
    i = columns.index(name)
    return [list(row)[i] for row in field(batch, "rows")]


def _rows(batch):
    return [list(row) for row in field(batch, "rows")]


def test_ac_lmod_006_wordings_and_joins(tmp_path):
    result = ledger_modeler.model_ledger(
        _ledger(), _detection(), joins=JOINS, repo_root=str(tmp_path)
    )
    _model, batches = result
    batches = list(batches)

    claim = _batch(batches, "claim")
    observation = _batch(batches, "observation")
    assert _column(claim, "claim_id") == ["c1", None]
    assert _column(observation, "claim_id") == ["c1", "c1", "c1", None]
    assert _column(claim, "group_id") == ["g1", None]

    claim_value = _batch(batches, "claim_value")
    assert list(field(claim_value, "columns")) == [
        "claim_key",
        "value",
        "observations",
        "first_seen",
        "last_seen",
    ]
    assert _rows(claim_value) == [
        ["e|n", "use nohup or tmux", "1", R1_AT, R1_AT],
        ["e|n", "Use  tmux", "2", R2_AT, R2_AT],
        ["r|n", "use nohup or tmux", "1", R1_AT, R1_AT],
    ]

    claim_join = _batch(batches, "claim_join")
    assert list(field(claim_join, "columns")) == [
        "observation_id",
        "matched_observation_id",
        "claim_id",
        "claim_key",
        "wording",
        "matched_wording",
        "quote",
        "matched_quote",
    ]
    assert _rows(claim_join) == [
        ["q2", "q1", "c1", "e|n", "Use  tmux", "use nohup or tmux", "I would use tmux", "use nohup"]
    ]


def test_ac_lmod_006_vetoes(tmp_path):
    vetoes = [
        {"rule": "kind", "claim_key": "a|x", "other_claim_key": "a|y", "confidence": 0.9},
        {"rule": "quote", "claim_key": "a|x", "other_claim_key": "a|y", "confidence": 0.8},
    ]
    _model, batches = ledger_modeler.model_ledger(
        _ledger(), _detection(), joins=JOINS, vetoes=vetoes, repo_root=str(tmp_path)
    )
    claim_veto = _batch(list(batches), "claim_veto")
    assert list(field(claim_veto, "columns")) == [
        "claim_key",
        "other_claim_key",
        "rule",
        "confidence",
    ]
    assert _rows(claim_veto) == [["a|x", "a|y", "kind", "0.9"]]