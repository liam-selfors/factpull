# hotdocs-criterion: sha256:d09473c7268b45473ec775df3a503cc48fd4c1a2f1fcbcd135b5a37ea7aff155
import hashlib

import discrepancy_detector


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


A = "entity|action_item|reallocate cmp value to llodra"
B = "attribute|decision|deal allocation|owner"
C = "relationship|decision|deal allocation|decided_by|person|john llodra"
D = "attribute|risk|cmp|amount"
E = "entity|decision|original value"

NOW = "2026-12-10T10:00:00Z"
CURRENT = {"a": "ha", "b": "hb"}


def _dataclass_ledger(runs, observations, events):
    import dataclasses

    @dataclasses.dataclass(eq=True)
    class Ledger:
        runs: list
        observations: list
        events: list

    return Ledger(runs=runs, observations=observations, events=events)


def _evidence(source_id):
    return {"source_id": source_id, "location": None, "quote": "q", "confidence": 0.9}


def _fact(kind, entity_type, entity_name, source_id, attribute=None, value=None,
          relation=None, target_type=None, target_name=None):
    return {
        "kind": kind,
        "entity_type": entity_type,
        "entity_name": entity_name,
        "attribute": attribute,
        "value": value,
        "value_type": "string" if kind == "attribute" else None,
        "target_type": target_type,
        "target_name": target_name,
        "relation": relation,
        "evidence": _evidence(source_id),
    }


def _run(run_id, source_id, content_hash):
    return {
        "run_id": run_id,
        "kind": "extract",
        "source_id": source_id,
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": 1,
        "output_digest": "d-" + run_id,
        "started_at": "2026-12-01T00:00:00Z",
    }


def _obs(obs_id, run_id, claim_key, fact):
    return {
        "observation_id": obs_id,
        "run_id": run_id,
        "claim_key": claim_key,
        "fact": fact,
        "message_id": None,
    }


def build_ledger():
    runs = [_run("ra", "a", "ha"), _run("rb", "b", "hb")]
    x1 = _obs("x1", "ra", A, _fact("entity", "action_item", "Reallocate CMP value to Llodra", "a"))
    x2 = _obs("x2", "rb", B, _fact("attribute", "decision", "Deal allocation", "b",
                                    attribute="owner", value="Jeff Ader"))
    x3 = _obs("x3", "rb", C, _fact("relationship", "decision", "Deal allocation", "b",
                                    relation="decided_by", target_type="person",
                                    target_name="John Llodra"))
    x5 = _obs("x5", "ra", D, _fact("attribute", "risk", "CMP", "a",
                                    attribute="amount", value="$5 MM"))
    x4_fact = _fact("attribute", "decision", "Original value", "b",
                    attribute="value", value="$4 MM")
    x4 = _obs("x4", "rb", D, x4_fact)
    x4["entity_key"] = E
    x6 = _obs("x6", "rb", E, _fact("entity", "decision", "Original value", "b"))
    observations = [x1, x2, x3, x5, x4, x6]
    return _dataclass_ledger(runs, observations, [])


def _did(kind, key):
    return hashlib.sha256((kind + "|" + key).encode("utf-8")).hexdigest()[:16]


def _kinds_keys(detection):
    return [(field(d, "kind"), field(d, "claim_key")) for d in field(detection, "discrepancies")]


def test_contradiction_filtering_and_fields():
    ledger = build_ledger()
    detection = discrepancy_detector.detect(
        ledger, CURRENT, now=NOW,
        contradictions=[[C, A], [B, A], [A, B], ["entity|x|missing", A], [A, A], [E, D]],
    )
    assert _kinds_keys(detection) == [("value_conflict", D), ("contradiction", A)]

    contradiction = field(detection, "discrepancies")[1]
    expected_id = _did("contradiction", A + "||" + B)
    assert field(contradiction, "discrepancy_id") == expected_id
    assert discrepancy_detector.discrepancy_id("contradiction", A + "||" + B) == expected_id
    assert field(contradiction, "status") == "open"
    assert list(field(contradiction, "values")) == [
        'action_item "Reallocate CMP value to Llodra"',
        'decision "Deal allocation": owner = jeff ader',
    ]
    assert list(field(contradiction, "observation_ids")) == ["x1", "x2"]
    assert list(field(contradiction, "source_ids")) == ["a", "b"]
    assert field(contradiction, "suggested_check") == (
        'These claims disagree: action_item "Reallocate CMP value to Llodra" / '
        'decision "Deal allocation": owner = jeff ader. Check which one holds now.'
    )


def test_relationship_label_when_only_relationship_pair_given():
    ledger = build_ledger()
    detection = discrepancy_detector.detect(ledger, CURRENT, now=NOW, contradictions=[[C, A]])
    contradictions = [d for d in field(detection, "discrepancies")
                      if field(d, "kind") == "contradiction"]
    assert len(contradictions) == 1
    assert list(field(contradictions[0], "values")) == [
        'action_item "Reallocate CMP value to Llodra"',
        'decision "Deal allocation" decided_by "John Llodra"',
    ]


def test_no_contradictions_gives_only_value_conflict():
    ledger = build_ledger()
    detection = discrepancy_detector.detect(ledger, CURRENT, now=NOW)
    assert _kinds_keys(detection) == [("value_conflict", D)]