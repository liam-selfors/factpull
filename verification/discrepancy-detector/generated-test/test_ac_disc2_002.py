# hotdocs-criterion: sha256:e91993e0fdf633126ea84a9c006ec0aa8bb75b4ef9798aa331c34f580c44334a
"""AC-DISC2-002: detect finds value_conflict, unstable and superseded with the
stated ids, values, sources and suggested checks, and no low_support for a
claim with two observations or one that is unstable."""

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


def _normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def _claim_key(fact):
    kind = fact["kind"]
    if kind == "entity":
        parts = ["entity", fact["entity_type"], _normalize(fact["entity_name"])]
    elif kind == "attribute":
        parts = [
            "attribute",
            fact["entity_type"],
            _normalize(fact["entity_name"]),
            _normalize(fact["attribute"]),
        ]
    else:
        parts = [
            "relationship",
            fact["entity_type"],
            _normalize(fact["entity_name"]),
            _normalize(fact["relation"]),
            fact["target_type"],
            _normalize(fact["target_name"]),
        ]
    return "|".join(parts)


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    return _sha16(
        "|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest])
    )


def _observation_id(run_id, fact):
    return _sha16(
        run_id
        + "|"
        + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    )


def _evidence(confidence=0.9):
    return {"source_id": "s", "location": None, "quote": "q", "confidence": confidence}


def _attr(name, value):
    return {
        "kind": "attribute",
        "entity_type": "decision",
        "entity_name": name,
        "attribute": "value",
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": _evidence(),
    }


def _entity(entity_type, name, confidence=0.9):
    return {
        "kind": "entity",
        "entity_type": entity_type,
        "entity_name": name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": _evidence(confidence),
    }


def _rel(name, relation, target_type, target_name):
    return {
        "kind": "relationship",
        "entity_type": "decision",
        "entity_name": name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": target_type,
        "target_name": target_name,
        "relation": relation,
        "evidence": _evidence(),
    }


def _run(content_hash, pass_no, started_at, digest):
    rid = _run_id("s", content_hash, "m", "p", pass_no, digest)
    return {
        "run_id": rid,
        "kind": "extract",
        "source_id": "s",
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": pass_no,
        "output_digest": digest,
        "started_at": started_at,
    }


def _obs(run, fact):
    return {
        "observation_id": _observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": _claim_key(fact),
        "fact": fact,
        "message_id": None,
    }


def _build(include_o8=True):
    r1 = _run("h1", 1, "2026-12-09T10:00:00Z", "d1")
    r2 = _run("h1", 2, "2026-12-09T10:00:01Z", "d2")
    r0 = _run("h0", 1, "2026-12-01T10:00:00Z", "d0")
    o = {}
    o["o0"] = _obs(r0, _attr("Case thickness", "3 cm"))
    o["o1"] = _obs(r1, _attr("Case thickness", "2.5 cm"))
    o["o2"] = _obs(r2, _attr("case thickness", "2.5 cm"))
    o["o3"] = _obs(r1, _entity("action_item", "Write report"))
    o["o4"] = _obs(r1, _attr("Case thickness", "2 cm"))
    o["o5"] = _obs(r1, _rel("Remove LCD", "supersedes", "decision", "Basic LCD"))
    o["o6"] = _obs(r2, _rel("Remove LCD", "supersedes", "decision", "Basic LCD"))
    o["o7"] = _obs(r1, _entity("risk", "Yellow", 0.6))
    o["o8"] = _obs(r2, _entity("risk", "Yellow", 0.6))
    order = ["o0", "o1", "o2", "o3", "o4", "o5", "o6", "o7", "o8"]
    if not include_o8:
        order.remove("o8")
    ledger = Ledger(
        runs=[r0, r1, r2],
        observations=[o[k] for k in order],
        events=[],
    )
    return ledger, o


def _detect(ledger, repo_root):
    return discrepancy_detector.detect(
        ledger, {"s": "h1"}, now="2026-12-09T11:00:00Z", repo_root=repo_root
    )


def test_ac_disc2_002_kinds_values_and_checks(tmp_path):
    ledger, o = _build()
    result = _detect(ledger, str(tmp_path))
    discs = list(field(result, "discrepancies"))

    case_key = o["o1"]["claim_key"]
    report_key = o["o3"]["claim_key"]
    lcd_key = o["o5"]["claim_key"]
    yellow_key = o["o7"]["claim_key"]
    assert o["o2"]["claim_key"] == case_key

    got = [
        (field(d, "kind"), field(d, "status"), field(d, "claim_key")) for d in discs
    ]
    assert got == [
        ("value_conflict", "open", case_key),
        ("unstable", "open", report_key),
        ("superseded", "accepted", lcd_key),
    ]

    vc = discs[0]
    assert list(field(vc, "values")) == ["2 cm", "2.5 cm"]
    assert list(field(vc, "observation_ids")) == [
        o["o1"]["observation_id"],
        o["o2"]["observation_id"],
        o["o4"]["observation_id"],
    ]
    assert list(field(vc, "source_ids")) == ["s"]
    assert field(vc, "discrepancy_id") == discrepancy_detector.discrepancy_id(
        "value_conflict", case_key
    )
    assert field(vc, "suggested_check") == (
        "Values differ: 2 cm / 2.5 cm. Check the quoted evidence and resolve to one value."
    )

    un = discs[1]
    assert field(un, "suggested_check") == (
        'Seen in 1 of 2 passes. Re-read "q" in s and confirm or reject: action_item "Write report".'
    )

    assert all(field(d, "claim_key") != yellow_key for d in discs)


def test_ac_disc2_002_without_o8_no_low_support_for_yellow(tmp_path):
    ledger, o = _build(include_o8=False)
    result = _detect(ledger, str(tmp_path))
    discs = list(field(result, "discrepancies"))
    yellow_key = o["o7"]["claim_key"]

    yellow = [d for d in discs if field(d, "claim_key") == yellow_key]
    assert not any(field(d, "kind") == "low_support" for d in yellow)
    assert not any(field(d, "kind") == "low_support" for d in discs)
    assert [field(d, "kind") for d in yellow] == ["unstable"]