# hotdocs-criterion: sha256:2a8f333a7179c97c3b85347ad5b84093c7e9e9b95d77ad4e0487d0b8f96f9491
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
        parts = ["attribute", fact["entity_type"], normalize(fact["entity_name"]), normalize(fact["attribute"])]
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
RUN_SOURCES = {"r1": "s", "r2": "t", "r3": "u", "r4": "m", "r5": "d"}


def make_runs():
    runs = []
    for rid, src in RUN_SOURCES.items():
        runs.append({
            "run_id": rid,
            "kind": "extract",
            "source_id": src,
            "content_hash": CURRENT[src],
            "model": "m",
            "prompt_version": "p",
            "pass_no": 1,
            "output_digest": "digest-" + rid,
            "started_at": STARTED,
        })
    return runs


def make_fact(kind, name, src, attribute=None, value=None, relation=None, target=None, start=None):
    return {
        "kind": kind,
        "entity_type": "decision",
        "entity_name": name,
        "attribute": attribute,
        "value": value if kind == "attribute" else None,
        "value_type": "string" if kind == "attribute" else None,
        "target_type": "decision" if kind == "relationship" else None,
        "target_name": target,
        "relation": relation,
        "evidence": {
            "source_id": src,
            "location": {"start": start} if start is not None else None,
            "quote": "q",
            "confidence": 0.9,
        },
    }


def obs(oid, rid, fact, key=None):
    return {
        "observation_id": oid,
        "run_id": rid,
        "claim_key": key if key is not None else claim_key(fact),
        "fact": fact,
        "message_id": None,
    }


def observations(with_o6=True, with_entities=False):
    out = [
        obs("o1", "r1", make_fact("attribute", "Budget", "s", attribute="amount", value="$4MM", start=100)),
        obs("o2", "r1", make_fact("attribute", "Budget", "s", attribute="amount", value="$5MM", start=900)),
        obs("o3", "r2", make_fact("attribute", "Raptor approval", "t", attribute="date", value="2000-05")),
        obs("o4", "r3", make_fact("attribute", "Raptor approval", "u", attribute="date", value="May 2000")),
    ]
    if with_entities:
        out.append(obs("o9", "r4", make_fact("entity", "Advanced chip", "m")))
    out.append(obs("o5", "r4", make_fact("attribute", "Advanced chip", "m", attribute="chip",
                                         value="advanced chip", start=50), key="K"))
    if with_o6:
        out.append(obs("o6", "r4", make_fact("relationship", "Regular chip", "m", relation="supersedes",
                                             target="Advanced chip", start=400)))
    if with_entities:
        out.append(obs("o8", "r5", make_fact("entity", "Chip", "d")))
    out.append(obs("o7", "r5", make_fact("attribute", "Chip", "d", attribute="chip",
                                         value="regular chip"), key="K"))
    return out


def make_ledger(**kw):
    return Ledger(runs=make_runs(), observations=observations(**kw), events=[])


def run_detect(ledger, **kw):
    return discrepancy_detector.detect(ledger, dict(CURRENT), now=NOW, **kw)


def claim_by_key(detection, key):
    found = [c for c in field(detection, "claims") if field(c, "claim_key") == key]
    assert len(found) == 1, key
    return found[0]


def discs(detection, key, kind):
    return [d for d in field(detection, "discrepancies")
            if field(d, "claim_key") == key and field(d, "kind") == kind]


BUDGET_KEY = claim_key({"kind": "attribute", "entity_type": "decision", "entity_name": "Budget",
                        "attribute": "amount"})
RAPTOR_KEY = claim_key({"kind": "attribute", "entity_type": "decision", "entity_name": "Raptor approval",
                        "attribute": "date"})
REL_KEY = claim_key({"kind": "relationship", "entity_type": "decision", "entity_name": "Regular chip",
                     "relation": "supersedes", "target_type": "decision", "target_name": "Advanced chip"})
CHIP_ENTITY_KEY = claim_key({"kind": "entity", "entity_type": "decision", "entity_name": "Chip"})
ADV_ENTITY_KEY = claim_key({"kind": "entity", "entity_type": "decision", "entity_name": "Advanced chip"})


def test_retired_and_canonical_values():
    det = run_detect(make_ledger())
    all_discs = field(det, "discrepancies")
    assert not [d for d in all_discs if field(d, "kind") == "value_conflict"]

    budget = claim_by_key(det, BUDGET_KEY)
    assert field(budget, "current_value") == "$5mm"
    sup = discs(det, BUDGET_KEY, "superseded")
    assert len(sup) == 1
    assert field(sup[0], "status") == "accepted"
    assert list(field(sup[0], "values")) == ["$4mm", "$5mm"]
    assert field(sup[0], "suggested_check") == (
        "amount changed to $5mm; earlier $4mm. Confirm the earlier value no longer holds.")

    raptor = claim_by_key(det, RAPTOR_KEY)
    assert field(raptor, "current_value") == "2000-05"
    rvals = [v for v in field(det, "values") if field(v, "claim_key") == RAPTOR_KEY]
    assert len(rvals) == 1
    assert field(rvals[0], "value") == "2000-05"
    assert field(rvals[0], "observations") == 2

    k = claim_by_key(det, "K")
    assert field(k, "current_value") == "regular chip"
    ksup = discs(det, "K", "superseded")
    assert len(ksup) == 1
    assert field(ksup[0], "status") == "accepted"
    assert list(field(ksup[0], "values")) == ["advanced chip", "regular chip"]
    assert field(ksup[0], "suggested_check") == (
        "chip changed to regular chip; earlier advanced chip. Confirm the earlier value no longer holds.")

    claim_by_key(det, REL_KEY)
    rsup = discs(det, REL_KEY, "superseded")
    assert len(rsup) == 1
    assert field(rsup[0], "status") == "accepted"


def test_without_supersedes_is_value_conflict():
    det = run_detect(make_ledger(with_o6=False))
    vc = discs(det, "K", "value_conflict")
    assert len(vc) == 1
    assert field(vc[0], "status") == "open"
    assert list(field(vc[0], "values")) == ["advanced chip", "regular chip"]
    assert field(claim_by_key(det, "K"), "current_value") == "advanced chip"


def test_contradictions_with_retired_entity_dropped():
    ledger = make_ledger(with_entities=True)
    contradictions = [["K", CHIP_ENTITY_KEY], [ADV_ENTITY_KEY, CHIP_ENTITY_KEY]]
    det = run_detect(ledger, contradictions=contradictions)
    claim_by_key(det, "K")
    claim_by_key(det, CHIP_ENTITY_KEY)
    claim_by_key(det, ADV_ENTITY_KEY)
    assert not [d for d in field(det, "discrepancies") if field(d, "kind") == "contradiction"]