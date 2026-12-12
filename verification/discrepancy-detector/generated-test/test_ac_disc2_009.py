# hotdocs-criterion: sha256:cd94a26c19e1f4c4ad844b7515a7dd3a84759b24682cbaa095b288269178265a
import hashlib
import json
from dataclasses import dataclass, field as dc_field

import discrepancy_detector


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@dataclass(eq=True)
class Ledger:
    runs: list = dc_field(default_factory=list)
    observations: list = dc_field(default_factory=list)
    events: list = dc_field(default_factory=list)


A = "entity|action_item|reallocate cmp value to llodra"
B = "attribute|decision|deal allocation|owner"
C = "relationship|decision|deal allocation|decided_by|person|john llodra"
D = "attribute|risk|cmp|amount"
E = "entity|decision|original value"


def sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def make_run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    return sha16("|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest]))


def make_observation_id(run_id, fact):
    return sha16(run_id + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


def evidence(source_id):
    return {"source_id": source_id, "location": None, "quote": "q", "confidence": 0.9}


def entity_fact(source_id, entity_type, entity_name):
    return {
        "kind": "entity",
        "entity_type": entity_type,
        "entity_name": entity_name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": evidence(source_id),
    }


def attribute_fact(source_id, entity_type, entity_name, attribute, value):
    return {
        "kind": "attribute",
        "entity_type": entity_type,
        "entity_name": entity_name,
        "attribute": attribute,
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": evidence(source_id),
    }


def relationship_fact(source_id, entity_type, entity_name, relation, target_type, target_name):
    return {
        "kind": "relationship",
        "entity_type": entity_type,
        "entity_name": entity_name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": target_type,
        "target_name": target_name,
        "relation": relation,
        "evidence": evidence(source_id),
    }


def build():
    ra_id = make_run_id("a", "ha", "m", "p", 1, "da")
    rb_id = make_run_id("b", "hb", "m", "p", 1, "db")
    runs = [
        {"run_id": ra_id, "kind": "extract", "source_id": "a", "content_hash": "ha", "model": "m",
         "prompt_version": "p", "pass_no": 1, "output_digest": "da", "started_at": "2026-12-01T00:00:00Z"},
        {"run_id": rb_id, "kind": "extract", "source_id": "b", "content_hash": "hb", "model": "m",
         "prompt_version": "p", "pass_no": 1, "output_digest": "db", "started_at": "2026-12-01T00:00:00Z"},
    ]

    def obs(run, fact, claim_key, entity_key=None):
        o = {
            "observation_id": make_observation_id(run, fact),
            "run_id": run,
            "claim_key": claim_key,
            "fact": fact,
            "message_id": None,
        }
        if entity_key is not None:
            o["entity_key"] = entity_key
        return o

    x1 = obs(ra_id, entity_fact("a", "action_item", "Reallocate CMP value to Llodra"), A)
    x2 = obs(rb_id, attribute_fact("b", "decision", "Deal allocation", "owner", "Jeff Ader"), B)
    x3 = obs(rb_id, relationship_fact("b", "decision", "Deal allocation", "decided_by", "person", "John Llodra"), C)
    x5 = obs(ra_id, attribute_fact("a", "risk", "CMP", "amount", "$5 MM"), D)
    x4 = obs(rb_id, attribute_fact("b", "decision", "Original value", "value", "$4 MM"),
             "attribute|risk|cmp|amount", entity_key="entity|decision|original value")
    x6 = obs(rb_id, entity_fact("b", "decision", "Original value"), E)
    observations = [x1, x2, x3, x5, x4, x6]
    ledger = Ledger(runs=runs, observations=observations, events=[])
    return ledger, {"x1": x1, "x2": x2}


def run_detect(contradictions):
    ledger, xs = build()
    det = discrepancy_detector.detect(
        ledger, {"a": "ha", "b": "hb"}, now="2026-12-10T10:00:00Z",
        contradictions=contradictions,
    )
    return det, xs


def test_ac_disc2_009_contradictions_filtered_and_kept():
    det, xs = run_detect([[C, A], [B, A], [A, B], ["entity|x|missing", A], [A, A], [E, D]])
    discs = list(field(det, "discrepancies"))
    assert [(field(d, "kind"), field(d, "claim_key")) for d in discs] == [
        ("value_conflict", D),
        ("contradiction", A),
    ]
    c = discs[1]
    expected_id = sha16("contradiction|" + A + "||" + B)
    assert field(c, "discrepancy_id") == expected_id
    assert field(c, "discrepancy_id") == discrepancy_detector.discrepancy_id("contradiction", A + "||" + B)
    assert field(c, "status") == "open"
    assert list(field(c, "values")) == [
        'action_item "Reallocate CMP value to Llodra"',
        'decision "Deal allocation": owner = jeff ader',
    ]
    assert list(field(c, "observation_ids")) == [xs["x1"]["observation_id"], xs["x2"]["observation_id"]]
    assert list(field(c, "source_ids")) == ["a", "b"]
    assert field(c, "suggested_check") == (
        'These claims disagree: action_item "Reallocate CMP value to Llodra" / '
        'decision "Deal allocation": owner = jeff ader. Check which one holds now.'
    )


def test_ac_disc2_009_relationship_label():
    det, xs = run_detect([[C, A]])
    contras = [d for d in field(det, "discrepancies") if field(d, "kind") == "contradiction"]
    assert len(contras) == 1
    assert list(field(contras[0], "values")) == [
        'action_item "Reallocate CMP value to Llodra"',
        'decision "Deal allocation" decided_by "John Llodra"',
    ]


def test_ac_disc2_009_no_contradictions():
    det, xs = run_detect([])
    discs = list(field(det, "discrepancies"))
    assert [(field(d, "kind"), field(d, "claim_key")) for d in discs] == [("value_conflict", D)]