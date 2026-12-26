# hotdocs-criterion: sha256:bcc91253280dcd39ce82764bb26215a7ec03d8d62ab814847317d97d33554232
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


def normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def claim_key(fact):
    kind = fact["kind"]
    if kind == "entity":
        parts = ["entity", fact["entity_type"], normalize(fact["entity_name"])]
    elif kind == "attribute":
        parts = ["attribute", fact["entity_type"], normalize(fact["entity_name"]),
                 normalize(fact["attribute"])]
    else:
        parts = ["relationship", fact["entity_type"], normalize(fact["entity_name"]),
                 normalize(fact["relation"]), fact["target_type"], normalize(fact["target_name"])]
    return "|".join(parts)


def run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    text = "|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest])
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def observation_id(rid, fact):
    text = rid + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


STARTED = "2026-12-20T10:00:00Z"
NOW = "2026-12-20T11:00:00Z"
CURRENT = {"s": "h1", "t": "h2", "u": "h3", "m": "h4", "d": "h5"}


def make_run(source_id, content_hash):
    rid = run_id(source_id, content_hash, "m", "p", 1, "digest-" + source_id)
    return {
        "run_id": rid,
        "kind": "extract",
        "source_id": source_id,
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": 1,
        "output_digest": "digest-" + source_id,
        "started_at": STARTED,
    }


RUNS = {
    "r1": make_run("s", "h1"),
    "r2": make_run("t", "h2"),
    "r3": make_run("u", "h3"),
    "r4": make_run("m", "h4"),
    "r5": make_run("d", "h5"),
}


def evidence(run, start):
    return {
        "source_id": run["source_id"],
        "location": None if start is None else {"start": start},
        "quote": "q",
        "confidence": 0.9,
    }


def attr_fact(run, name, attribute, value, start):
    return {
        "kind": "attribute",
        "entity_type": "decision",
        "entity_name": name,
        "attribute": attribute,
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": evidence(run, start),
    }


def rel_fact(run, name, relation, target_name, start):
    return {
        "kind": "relationship",
        "entity_type": "decision",
        "entity_name": name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": "decision",
        "target_name": target_name,
        "relation": relation,
        "evidence": evidence(run, start),
    }


def entity_fact(run, name, start):
    return {
        "kind": "entity",
        "entity_type": "decision",
        "entity_name": name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": evidence(run, start),
    }


def obs(run_name, fact, key=None):
    run = RUNS[run_name]
    k = key if key is not None else claim_key(fact)
    return {
        "observation_id": observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": k,
        "fact": fact,
        "message_id": None,
    }


def build_observations():
    o = {}
    o["o1"] = obs("r1", attr_fact(RUNS["r1"], "Budget", "amount", "$4MM", 100))
    o["o2"] = obs("r1", attr_fact(RUNS["r1"], "Budget", "amount", "$5MM", 900))
    o["o3"] = obs("r2", attr_fact(RUNS["r2"], "Raptor approval", "date", "2000-05", None))
    o["o4"] = obs("r3", attr_fact(RUNS["r3"], "Raptor approval", "date", "May 2000", None))
    o["o5"] = obs("r4", attr_fact(RUNS["r4"], "Advanced chip", "chip", "advanced chip", 50), "K")
    o["o6"] = obs("r4", rel_fact(RUNS["r4"], "Regular chip", "supersedes", "Advanced chip", 400))
    o["o7"] = obs("r5", attr_fact(RUNS["r5"], "Chip", "chip", "regular chip", None), "K")
    o["o8"] = obs("r5", entity_fact(RUNS["r5"], "Chip", None))
    o["o9"] = obs("r4", entity_fact(RUNS["r4"], "Advanced chip", None))
    return o


def make_ledger(order):
    o = build_observations()
    return Ledger(
        runs=[dict(RUNS[k]) for k in ("r1", "r2", "r3", "r4", "r5")],
        observations=[o[k] for k in order],
        events=[],
    )


def run_detect(ledger, **kwargs):
    return discrepancy_detector.detect(ledger, dict(CURRENT), now=NOW, **kwargs)


def claims_of(detection):
    return list(field(detection, "claims"))


def discs_of(detection):
    return list(field(detection, "discrepancies"))


def find_claim(detection, key):
    found = [c for c in claims_of(detection) if field(c, "claim_key") == key]
    assert len(found) == 1, (key, found)
    return found[0]


def discs_for(detection, key, kind):
    return [d for d in discs_of(detection)
            if field(d, "claim_key") == key and field(d, "kind") == kind]


def key_attr(name, attribute):
    return claim_key({"kind": "attribute", "entity_type": "decision",
                      "entity_name": name, "attribute": attribute})


def key_entity(name):
    return claim_key({"kind": "entity", "entity_type": "decision", "entity_name": name})


FULL_ORDER = ["o1", "o2", "o3", "o4", "o5", "o6", "o7"]


def test_retired_entities_and_canonical_values():
    det = run_detect(make_ledger(FULL_ORDER))

    assert not [d for d in discs_of(det) if field(d, "kind") == "value_conflict"]

    budget_key = key_attr("Budget", "amount")
    budget = find_claim(det, budget_key)
    assert field(budget, "current_value") == "$5mm"
    sup = discs_for(det, budget_key, "superseded")
    assert len(sup) == 1
    assert field(sup[0], "status") == "accepted"
    assert list(field(sup[0], "values")) == ["$4mm", "$5mm"]
    assert field(sup[0], "suggested_check") == (
        "amount was given as $5mm, after $4mm. Confirm the earlier value no longer holds.")

    raptor_key = key_attr("Raptor approval", "date")
    raptor = find_claim(det, raptor_key)
    assert field(raptor, "current_value") == "2000-05"
    rvals = [v for v in field(det, "values") if field(v, "claim_key") == raptor_key]
    assert len(rvals) == 1
    assert field(rvals[0], "value") == "2000-05"
    assert field(rvals[0], "observations") == 2

    k = find_claim(det, "K")
    assert field(k, "current_value") == "regular chip"
    ksup = discs_for(det, "K", "superseded")
    assert len(ksup) == 1
    assert field(ksup[0], "status") == "accepted"
    assert list(field(ksup[0], "values")) == ["advanced chip", "regular chip"]
    assert field(ksup[0], "suggested_check") == (
        "chip was given as regular chip, after advanced chip. Confirm the earlier value no longer holds.")

    rel = [c for c in claims_of(det)
           if field(c, "kind") == "relationship" and field(c, "entity_name") == "Regular chip"]
    assert len(rel) == 1
    rel_key = field(rel[0], "claim_key")
    rsup = discs_for(det, rel_key, "superseded")
    assert len(rsup) == 1
    assert field(rsup[0], "status") == "accepted"


def test_without_supersedes_tie_goes_to_smaller_value():
    order = [x for x in FULL_ORDER if x != "o6"]
    det = run_detect(make_ledger(order))
    vc = discs_for(det, "K", "value_conflict")
    assert len(vc) == 1
    assert field(vc[0], "status") == "open"
    assert list(field(vc[0], "values")) == ["advanced chip", "regular chip"]
    assert field(find_claim(det, "K"), "current_value") == "advanced chip"


def test_contradictions_with_retired_entity_are_dropped():
    order = ["o1", "o2", "o3", "o4", "o9", "o5", "o6", "o8", "o7"]
    ek_chip = key_entity("Chip")
    ek_adv = key_entity("Advanced chip")
    contradictions = [["K", ek_chip], [ek_adv, ek_chip]]
    det = run_detect(make_ledger(order), contradictions=contradictions)
    keys = [field(c, "claim_key") for c in claims_of(det)]
    assert ek_chip in keys and ek_adv in keys and "K" in keys
    assert not [d for d in discs_of(det) if field(d, "kind") == "contradiction"]