# hotdocs-criterion: sha256:db104e83d8206a18b1ac5a80113eb63f3b252601b66ffbfe0d32accd377fa09e
import dataclasses

import discrepancy_detector


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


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


@dataclasses.dataclass(eq=True)
class Ledger:
    runs: list
    observations: list
    events: list


STARTED = "2026-12-20T10:00:00Z"
NOW = "2026-12-20T11:00:00Z"
CURRENT = {"s": "h1", "t": "h2", "u": "h3", "m": "h4", "d": "h5"}


def run(rid, source, h):
    return {
        "run_id": rid,
        "kind": "extract",
        "source_id": source,
        "content_hash": h,
        "model": "m",
        "prompt_version": "p",
        "pass_no": 1,
        "output_digest": "dig-" + rid,
        "started_at": STARTED,
    }


RUNS = [
    run("r1", "s", "h1"),
    run("r2", "t", "h2"),
    run("r3", "u", "h3"),
    run("r4", "m", "h4"),
    run("r5", "d", "h5"),
]
RUN_SOURCE = {r["run_id"]: r["source_id"] for r in RUNS}


def evidence(rid, start):
    return {
        "source_id": RUN_SOURCE[rid],
        "location": None if start is None else {"start": start},
        "quote": "q",
        "confidence": 0.9,
    }


def attr_fact(rid, name, attribute, value, start=None):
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
        "evidence": evidence(rid, start),
    }


def rel_fact(rid, name, relation, target, start=None):
    return {
        "kind": "relationship",
        "entity_type": "decision",
        "entity_name": name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": "decision",
        "target_name": target,
        "relation": relation,
        "evidence": evidence(rid, start),
    }


def entity_fact(rid, name, start=None):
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
        "evidence": evidence(rid, start),
    }


def obs(oid, rid, fact, key=None):
    return {
        "observation_id": oid,
        "run_id": rid,
        "claim_key": key if key is not None else claim_key(fact),
        "fact": fact,
        "message_id": None,
    }


O6_FACT = rel_fact("r4", "Regular chip", "supersedes", "Advanced chip", 400)


def base_observations(with_o6=True, with_entities=False):
    out = [
        obs("o1", "r1", attr_fact("r1", "Budget", "amount", "$4MM", 100)),
        obs("o2", "r1", attr_fact("r1", "Budget", "amount", "$5MM", 900)),
        obs("o3", "r2", attr_fact("r2", "Raptor approval", "date", "2000-05")),
        obs("o4", "r3", attr_fact("r3", "Raptor approval", "date", "May 2000")),
    ]
    if with_entities:
        out.append(obs("o9", "r4", entity_fact("r4", "Advanced chip")))
    out.append(obs("o5", "r4", attr_fact("r4", "Advanced chip", "chip", "advanced chip", 50), key="K"))
    if with_o6:
        out.append(obs("o6", "r4", O6_FACT))
    if with_entities:
        out.append(obs("o8", "r5", entity_fact("r5", "Chip")))
    out.append(obs("o7", "r5", attr_fact("r5", "Chip", "chip", "regular chip"), key="K"))
    return out


def make_ledger(observations):
    return Ledger(runs=[dict(r) for r in RUNS], observations=observations, events=[])


def claim_of(detection, key):
    found = [c for c in field(detection, "claims") if field(c, "claim_key") == key]
    assert found, "no claim " + repr(key)
    return found[0]


def discs(detection, kind=None, key=None):
    out = []
    for d in field(detection, "discrepancies"):
        if kind is not None and field(d, "kind") != kind:
            continue
        if key is not None and field(d, "claim_key") != key:
            continue
        out.append(d)
    return out


def budget_key():
    return claim_key(attr_fact("r1", "Budget", "amount", "$4MM"))


def raptor_key():
    return claim_key(attr_fact("r2", "Raptor approval", "date", "2000-05"))


def entity_key(name):
    return claim_key(entity_fact("r1", name))


def test_standing_values_and_retired_entities():
    ledger = make_ledger(base_observations())
    det = discrepancy_detector.detect(ledger, dict(CURRENT), now=NOW)

    assert discs(det, kind="value_conflict") == []

    bk = budget_key()
    assert field(claim_of(det, bk), "current_value") == "$5mm"
    sup = discs(det, kind="superseded", key=bk)
    assert len(sup) == 1
    assert field(sup[0], "status") == "accepted"
    assert list(field(sup[0], "values")) == ["$4mm", "$5mm"]
    assert field(sup[0], "suggested_check") == (
        "amount changed to $5mm; earlier $4mm. Confirm the earlier value no longer holds."
    )

    rk = raptor_key()
    assert field(claim_of(det, rk), "current_value") == "2000-05"
    rvals = [v for v in field(det, "values") if field(v, "claim_key") == rk]
    assert len(rvals) == 1
    assert field(rvals[0], "value") == "2000-05"
    assert field(rvals[0], "observations") == 2

    assert field(claim_of(det, "K"), "current_value") == "regular chip"
    ksup = discs(det, kind="superseded", key="K")
    assert len(ksup) == 1
    assert field(ksup[0], "status") == "accepted"
    assert list(field(ksup[0], "values")) == ["advanced chip", "regular chip"]
    assert field(ksup[0], "suggested_check") == (
        "chip changed to regular chip; earlier advanced chip. Confirm the earlier value no longer holds."
    )

    relk = claim_key(O6_FACT)
    claim_of(det, relk)
    rsup = discs(det, kind="superseded", key=relk)
    assert len(rsup) == 1
    assert field(rsup[0], "status") == "accepted"


def test_without_supersedes_tie_goes_to_smaller_value():
    ledger = make_ledger(base_observations(with_o6=False))
    det = discrepancy_detector.detect(ledger, dict(CURRENT), now=NOW)

    vc = discs(det, kind="value_conflict", key="K")
    assert len(vc) == 1
    assert field(vc[0], "status") == "open"
    assert list(field(vc[0], "values")) == ["advanced chip", "regular chip"]
    assert field(claim_of(det, "K"), "current_value") == "advanced chip"


def test_contradictions_with_retired_entity_are_dropped():
    ledger = make_ledger(base_observations(with_o6=True, with_entities=True))
    contradictions = [
        ["K", entity_key("Chip")],
        [entity_key("Advanced chip"), entity_key("Chip")],
    ]
    det = discrepancy_detector.detect(
        ledger, dict(CURRENT), now=NOW, contradictions=contradictions
    )
    claim_of(det, "K")
    claim_of(det, entity_key("Chip"))
    claim_of(det, entity_key("Advanced chip"))
    assert discs(det, kind="contradiction") == []