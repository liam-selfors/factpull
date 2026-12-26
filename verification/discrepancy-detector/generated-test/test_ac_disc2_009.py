# hotdocs-criterion: sha256:6f14eed2b9e7cf700315ba2a1614129ee270e060243f4f6e1b47b7d545b711d5
import dataclasses
import hashlib
import json

import discrepancy_detector


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@dataclasses.dataclass(eq=True)
class Ledger:
    runs: list
    observations: list
    events: list


A = "entity|action_item|reallocate cmp value to llodra"
B = "attribute|decision|deal allocation|owner"
C = "relationship|decision|deal allocation|decided_by|person|john llodra"
D = "attribute|risk|cmp|amount"
E = "entity|decision|original value"


def _h16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    return _h16("|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest]))


def _observation_id(run_id, fact):
    return _h16(run_id + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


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
        "evidence": {"source_id": source_id, "location": None, "quote": "q", "confidence": 0.9},
    }


def _build():
    ra_id = _run_id("a", "ha", "m", "p", 1, "da")
    rb_id = _run_id("b", "hb", "m", "p", 1, "db")
    runs = [
        {"run_id": ra_id, "kind": "extract", "source_id": "a", "content_hash": "ha", "model": "m",
         "prompt_version": "p", "pass_no": 1, "output_digest": "da", "started_at": "2026-12-01T00:00:00Z"},
        {"run_id": rb_id, "kind": "extract", "source_id": "b", "content_hash": "hb", "model": "m",
         "prompt_version": "p", "pass_no": 1, "output_digest": "db", "started_at": "2026-12-01T00:00:00Z"},
    ]
    specs = [
        ("x1", ra_id, _fact("entity", "action_item", "Reallocate CMP value to Llodra", "a"), A, None),
        ("x2", rb_id, _fact("attribute", "decision", "Deal allocation", "b", attribute="owner",
                            value="Jeff Ader"), B, None),
        ("x3", rb_id, _fact("relationship", "decision", "Deal allocation", "b", relation="decided_by",
                            target_type="person", target_name="John Llodra"), C, None),
        ("x5", ra_id, _fact("attribute", "risk", "CMP", "a", attribute="amount", value="$5 MM"), D, None),
        ("x4", rb_id, _fact("attribute", "decision", "Original value", "b", attribute="value",
                            value="$4 MM"), D, E),
        ("x6", rb_id, _fact("entity", "decision", "Original value", "b"), E, None),
    ]
    observations = []
    ids = {}
    for name, rid, fact, ck, ek in specs:
        oid = _observation_id(rid, fact)
        ids[name] = oid
        obs = {
            "observation_id": oid,
            "run_id": rid,
            "claim_key": ck,
            "fact": fact,
            "message_id": None,
        }
        if ek is not None:
            obs["entity_key"] = ek
        observations.append(obs)
    return Ledger(runs=runs, observations=observations, events=[]), ids


def _detect(contradictions, tmp_path):
    ledger, ids = _build()
    result = discrepancy_detector.detect(
        ledger, {"a": "ha", "b": "hb"}, now="2026-12-10T10:00:00Z",
        contradictions=contradictions, repo_root=str(tmp_path),
    )
    return result, ids


def test_contradiction_filtering_and_fields(tmp_path):
    result, ids = _detect([[C, A], [B, A], [A, B], ["entity|x|missing", A], [A, A], [E, D]], tmp_path)
    discs = list(field(result, "discrepancies"))
    pairs = [(field(d, "kind"), field(d, "claim_key")) for d in discs]
    assert pairs == [("value_conflict", D), ("contradiction", A)]

    c = discs[1]
    assert field(c, "discrepancy_id") == discrepancy_detector.discrepancy_id("contradiction", A + "||" + B)
    assert field(c, "status") == "open"
    assert list(field(c, "values")) == [
        'action_item "Reallocate CMP value to Llodra"',
        'decision "Deal allocation": owner = jeff ader',
    ]
    assert list(field(c, "observation_ids")) == [ids["x1"], ids["x2"]]
    assert list(field(c, "source_ids")) == ["a", "b"]
    assert field(c, "suggested_check") == (
        'These claims disagree: action_item "Reallocate CMP value to Llodra" / '
        'decision "Deal allocation": owner = jeff ader. Check which one holds now.'
    )


def test_relationship_label_when_only_c_a_given(tmp_path):
    result, _ = _detect([[C, A]], tmp_path)
    discs = [d for d in field(result, "discrepancies") if field(d, "kind") == "contradiction"]
    assert len(discs) == 1
    assert list(field(discs[0], "values")) == [
        'action_item "Reallocate CMP value to Llodra"',
        'decision "Deal allocation" decided_by "John Llodra"',
    ]


def test_no_contradictions_gives_only_value_conflict(tmp_path):
    result, _ = _detect([], tmp_path)
    discs = list(field(result, "discrepancies"))
    assert [(field(d, "kind"), field(d, "claim_key")) for d in discs] == [("value_conflict", D)]