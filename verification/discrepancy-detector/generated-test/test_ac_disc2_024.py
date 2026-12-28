# hotdocs-criterion: sha256:f0b9cc81457e9c163c90a27aed2f7f887be935247e71ee831e3e44677fad9fda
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


def _h16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    return _h16("|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest]))


def _observation_id(run_id, fact):
    return _h16(run_id + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


def _attr_fact(source_id, name, value):
    return {
        "kind": "attribute",
        "entity_type": "contract",
        "entity_name": name,
        "attribute": "value",
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {"source_id": source_id, "location": None, "quote": "q", "confidence": 0.9},
    }


def _build():
    started = "2026-12-20T10:00:00Z"
    ra_id = _run_id("a.eml", "ha", "m", "p", 1, "da")
    rb_id = _run_id("b.eml", "hb", "m", "p", 1, "db")
    runs = [
        {"run_id": ra_id, "kind": "extraction", "source_id": "a.eml", "content_hash": "ha", "model": "m",
         "prompt_version": "p", "pass_no": 1, "output_digest": "da", "started_at": started},
        {"run_id": rb_id, "kind": "extraction", "source_id": "b.eml", "content_hash": "hb", "model": "m",
         "prompt_version": "p", "pass_no": 1, "output_digest": "db", "started_at": started},
    ]
    fa = _attr_fact("a.eml", "Alder", "1000")
    fb = _attr_fact("b.eml", "Brook", "500")
    oa = {"observation_id": _observation_id(ra_id, fa), "run_id": ra_id,
          "claim_key": "attribute|contract|alder|value", "fact": fa, "message_id": "m1"}
    ob = {"observation_id": _observation_id(rb_id, fb), "run_id": rb_id,
          "claim_key": "attribute|contract|brook|value", "fact": fb, "message_id": "m2"}
    ledger = Ledger(runs=runs, observations=[oa, ob], events=[])
    return ledger, oa, ob


DISPUTES = [{"claim_key": "attribute|contract|brook|value", "source_id": "b.eml", "corrections": [
    {"correction_id": "x1", "actor": "person:ann", "at": "2026-04-20T09:00:00Z", "note": "invoice", "value": "50"},
    {"correction_id": "x2", "actor": "person:bo", "at": "2026-04-22T09:00:00Z", "note": "memo", "value": None}]}]


def test_ac_disc2_024_correction_conflict_only_for_claims_of_detection():
    ledger, oa, ob = _build()

    det = discrepancy_detector.detect(ledger, {"a.eml": "ha", "b.eml": "hb"}, now="2026-12-20T11:00:00Z",
                                      disputes=DISPUTES)
    conflicts = [d for d in field(det, "discrepancies") if field(d, "kind") == "correction_conflict"]
    assert len(conflicts) == 1
    c = conflicts[0]
    assert field(c, "claim_key") == "attribute|contract|brook|value"
    assert list(field(c, "values")) == ["50", "not a fact"]
    assert list(field(c, "observation_ids")) == [ob["observation_id"]]

    ledger2, _, _ = _build()
    det2 = discrepancy_detector.detect(ledger2, {"a.eml": "ha"}, now="2026-12-20T11:00:00Z",
                                       disputes=DISPUTES)
    assert not any(field(d, "kind") == "correction_conflict" for d in field(det2, "discrepancies"))
    assert list(field(det2, "new_events")) == []