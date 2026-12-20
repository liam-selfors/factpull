# hotdocs-criterion: sha256:bb9af46cbf4b72b84bc73760760d3546ac90cdd44267ccfeac3ab0a656509c29
import hashlib
import json
import re
from dataclasses import dataclass, field as dc_field

import discrepancy_detector


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@dataclass(eq=True)
class Ledger:
    runs: list = dc_field(default_factory=list)
    observations: list = dc_field(default_factory=list)
    events: list = dc_field(default_factory=list)


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _normalize(text):
    if text is None:
        return ""
    return re.sub(r"\s+", " ", str(text).casefold()).strip()


def _claim_key(fact):
    kind = fact["kind"]
    if kind == "entity":
        parts = ["entity", fact["entity_type"], _normalize(fact["entity_name"])]
    elif kind == "attribute":
        parts = ["attribute", fact["entity_type"], _normalize(fact["entity_name"]),
                 _normalize(fact["attribute"])]
    else:
        parts = ["relationship", fact["entity_type"], _normalize(fact["entity_name"]),
                 _normalize(fact["relation"]), fact["target_type"],
                 _normalize(fact["target_name"])]
    return "|".join(parts)


def _run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    return _sha16("|".join([source_id, content_hash, model, prompt_version,
                            str(pass_no), output_digest]))


def _observation_id(run_id, fact):
    return _sha16(run_id + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"),
                                            ensure_ascii=False))


A = "entity|action_item|reallocate cmp value to llodra"
B = "attribute|decision|deal allocation|owner"
C = "relationship|decision|deal allocation|decided_by|person|john llodra"
D = "attribute|risk|cmp|amount"
E = "entity|decision|original value"


def _did(kind, key):
    return _sha16(kind + "|" + key)


def _evidence(source_id):
    return {"source_id": source_id, "location": None, "quote": "q", "confidence": 0.9}


def _entity(entity_type, name, source_id):
    return {
        "kind": "entity", "entity_type": entity_type, "entity_name": name,
        "attribute": None, "value": None, "value_type": None,
        "target_type": None, "target_name": None, "relation": None,
        "evidence": _evidence(source_id),
    }


def _attribute(entity_type, name, attribute, value, source_id):
    return {
        "kind": "attribute", "entity_type": entity_type, "entity_name": name,
        "attribute": attribute, "value": value, "value_type": "string",
        "target_type": None, "target_name": None, "relation": None,
        "evidence": _evidence(source_id),
    }


def _relationship(entity_type, name, relation, target_type, target_name, source_id):
    return {
        "kind": "relationship", "entity_type": entity_type, "entity_name": name,
        "attribute": None, "value": None, "value_type": None,
        "target_type": target_type, "target_name": target_name, "relation": relation,
        "evidence": _evidence(source_id),
    }


def _run(source_id, content_hash, digest):
    rid = _run_id(source_id, content_hash, "m", "p", 1, digest)
    return {
        "run_id": rid, "kind": "extract", "source_id": source_id,
        "content_hash": content_hash, "model": "m", "prompt_version": "p",
        "pass_no": 1, "output_digest": digest, "started_at": "2026-12-01T00:00:00Z",
    }


def _obs(run, fact, claim_key=None, entity_key=None):
    rid = run["run_id"]
    o = {
        "observation_id": _observation_id(rid, fact),
        "run_id": rid,
        "claim_key": claim_key if claim_key is not None else _claim_key(fact),
        "fact": fact,
        "message_id": None,
    }
    if entity_key is not None:
        o["entity_key"] = entity_key
    return o


def _build():
    ra = _run("a", "ha", "da")
    rb = _run("b", "hb", "db")
    x1 = _obs(ra, _entity("action_item", "Reallocate CMP value to Llodra", "a"))
    x2 = _obs(rb, _attribute("decision", "Deal allocation", "owner", "Jeff Ader", "b"))
    x3 = _obs(rb, _relationship("decision", "Deal allocation", "decided_by", "person",
                                "John Llodra", "b"))
    x5 = _obs(ra, _attribute("risk", "CMP", "amount", "$5 MM", "a"))
    x4 = _obs(rb, _attribute("decision", "Original value", "value", "$4 MM", "b"),
              claim_key=D, entity_key=E)
    x6 = _obs(rb, _entity("decision", "Original value", "b"))
    ledger = Ledger(runs=[ra, rb], observations=[x1, x2, x3, x5, x4, x6], events=[])
    return ledger, {"x1": x1, "x2": x2, "x3": x3, "x4": x4, "x5": x5, "x6": x6}


def _detect(ledger, contradictions):
    kwargs = {"now": "2026-12-10T10:00:00Z"}
    if contradictions is not None:
        kwargs["contradictions"] = contradictions
    return discrepancy_detector.detect(ledger, {"a": "ha", "b": "hb"}, **kwargs)


def test_ac_disc2_009_contradiction_filtering_and_grouping():
    ledger, obs = _build()
    assert obs["x1"]["claim_key"] == A
    assert obs["x2"]["claim_key"] == B
    assert obs["x3"]["claim_key"] == C
    assert obs["x5"]["claim_key"] == D
    assert obs["x6"]["claim_key"] == E

    detection = _detect(
        ledger,
        [[C, A], [B, A], [A, B], ["entity|x|missing", A], [A, A], [E, D]],
    )
    discs = list(field(detection, "discrepancies"))
    pairs = [(field(d, "kind"), field(d, "claim_key")) for d in discs]
    assert pairs == [("value_conflict", D), ("contradiction", A)]

    con = discs[1]
    assert field(con, "discrepancy_id") == _did("contradiction", A + "||" + B)
    assert field(con, "discrepancy_id") == discrepancy_detector.discrepancy_id(
        "contradiction", A + "||" + B)
    assert field(con, "status") == "open"
    assert list(field(con, "values")) == [
        'action_item "Reallocate CMP value to Llodra"',
        'decision "Deal allocation": owner = jeff ader',
    ]
    assert list(field(con, "observation_ids")) == [
        obs["x1"]["observation_id"], obs["x2"]["observation_id"],
    ]
    assert list(field(con, "source_ids")) == ["a", "b"]
    assert field(con, "suggested_check") == (
        'These claims disagree: action_item "Reallocate CMP value to Llodra" / '
        'decision "Deal allocation": owner = jeff ader. Check which one holds now.'
    )


def test_ac_disc2_009_relationship_label():
    ledger, _ = _build()
    detection = _detect(ledger, [[C, A]])
    cons = [d for d in field(detection, "discrepancies") if field(d, "kind") == "contradiction"]
    assert len(cons) == 1
    assert list(field(cons[0], "values")) == [
        'action_item "Reallocate CMP value to Llodra"',
        'decision "Deal allocation" decided_by "John Llodra"',
    ]


def test_ac_disc2_009_no_contradictions():
    ledger, _ = _build()
    detection = _detect(ledger, None)
    pairs = [(field(d, "kind"), field(d, "claim_key")) for d in field(detection, "discrepancies")]
    assert pairs == [("value_conflict", D)]