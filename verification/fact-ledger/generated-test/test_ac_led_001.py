# hotdocs-criterion: sha256:ae6873508f51150ceaa7249b913692f078c81d0d5f467db068fe381e36c3d41d
import hashlib
import json

import fact_ledger


def _fact():
    return {
        "kind": "attribute",
        "entity_type": "decision",
        "entity_name": "  Case   Thickness ",
        "attribute": "Value",
        "value": "2.5 cm",
        "value_type": "quantity",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": "s",
            "location": {"start": 0, "end": 3},
            "quote": "2.5",
            "confidence": 0.8,
        },
    }


def test_claim_key_attribute():
    f = _fact()
    assert fact_ledger.claim_key(f) == "attribute|decision|case thickness|value"


def test_claim_key_ignores_value():
    f = _fact()
    g = _fact()
    g["value"] = "3 cm"
    assert fact_ledger.claim_key(g) == fact_ledger.claim_key(f)
    assert fact_ledger.claim_key(g) == "attribute|decision|case thickness|value"


def test_claim_key_relationship():
    r = {
        "kind": "relationship",
        "entity_type": "answer",
        "entity_name": "Use systemd",
        "relation": "Answers",
        "target_type": "open_question",
        "target_name": "Restart on boot?",
    }
    assert (
        fact_ledger.claim_key(r)
        == "relationship|answer|use systemd|answers|open_question|restart on boot?"
    )


def test_claim_key_entity():
    e = {"kind": "entity", "entity_type": "risk", "entity_name": "MAE  Flood"}
    assert fact_ledger.claim_key(e) == "entity|risk|mae flood"


def test_normalize():
    assert fact_ledger.normalize(None) == ""
    assert fact_ledger.normalize(" A\tB ") == "a b"


def test_run_id():
    expected = hashlib.sha256("s|h|m|p|2|d".encode("utf-8")).hexdigest()[:16]
    assert fact_ledger.run_id("s", "h", "m", "p", 2, "d") == expected


def test_observation_id():
    f = _fact()
    payload = "r|" + json.dumps(
        f, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    expected = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]
    assert fact_ledger.observation_id("r", f) == expected