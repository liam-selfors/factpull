# hotdocs-criterion: sha256:2ed94244b95850675716f33581dddfb73a7d4f717429e7d2d4bed8b20a323e95
import copy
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


KEY = "attribute|contract|alder|value"
P2KEY = "attribute|contract|alder|phase_two_value"


def attr_fact(source_id, attribute, value, quote="q", confidence=0.9):
    return {
        "kind": "attribute",
        "entity_type": "contract",
        "entity_name": "Alder",
        "attribute": attribute,
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": source_id,
            "location": {"start": 0, "end": 1},
            "quote": quote,
            "confidence": confidence,
        },
    }


def make_run(source_id, content_hash, digest):
    rid = run_id(source_id, content_hash, "m", "p", 1, digest)
    return {
        "run_id": rid,
        "kind": "extract",
        "source_id": source_id,
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": 1,
        "output_digest": digest,
        "started_at": "2026-12-20T10:00:00Z",
    }


def make_obs(run, fact, message_id, extra=None):
    obs = {
        "observation_id": observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": claim_key(fact),
        "fact": fact,
        "message_id": message_id,
    }
    if extra:
        obs.update(extra)
    return obs


RA = make_run("a.eml", "ha", "da")
RB = make_run("b.eml", "hb", "db")
OA = make_obs(RA, attr_fact("a.eml", "value", "1000"), "m1")
OB = make_obs(RB, attr_fact("b.eml", "value", "10000"), "m2")
CURRENT = {"a.eml": "ha", "b.eml": "hb"}


def first_ledger():
    return Ledger(runs=copy.deepcopy([RA, RB]), observations=copy.deepcopy([OA, OB]), events=[])


def detect(ledger, now, tmp_path, **kw):
    return discrepancy_detector.detect(ledger, dict(CURRENT), now=now, repo_root=str(tmp_path), **kw)


def find_disc(detection, kind, key):
    return [d for d in field(detection, "discrepancies")
            if field(d, "kind") == kind and field(d, "claim_key") == key]


def find_claim(detection, key):
    found = [c for c in field(detection, "claims") if field(c, "claim_key") == key]
    assert len(found) == 1, found
    return found[0]


EVENT_FIELDS = ("event_id", "at", "discrepancy_id", "action", "actor", "note", "value", "fingerprint")


def _opened_ledger(tmp_path):
    d1 = detect(first_ledger(), "2026-12-20T11:00:00Z", tmp_path)
    vs = find_disc(d1, "value_conflict", KEY)
    assert len(vs) == 1
    v = vs[0]
    assert field(v, "status") == "open"
    vid = field(v, "discrepancy_id")
    assert vid == discrepancy_detector.discrepancy_id("value_conflict", KEY)
    opened = [e for e in field(d1, "new_events")
              if field(e, "discrepancy_id") == vid and field(e, "action") == "opened"]
    assert len(opened) == 1
    ev = opened[0]
    ev = dict(ev) if isinstance(ev, dict) else {k: field(ev, k) for k in EVENT_FIELDS}
    ledger = first_ledger()
    ledger.events.append(ev)
    for o in ledger.observations:
        if o["observation_id"] == OB["observation_id"]:
            o["fact"]["value"] = "1000"
    return ledger, vid


def test_value_conflict_opened(tmp_path):
    d1 = detect(first_ledger(), "2026-12-20T11:00:00Z", tmp_path)
    vs = find_disc(d1, "value_conflict", KEY)
    assert len(vs) == 1
    assert field(vs[0], "status") == "open"


def test_closed_with_closing_note(tmp_path):
    ledger, vid = _opened_ledger(tmp_path)
    d2 = detect(ledger, "2026-12-20T12:00:00Z", tmp_path,
                closing_notes={KEY: "source corrected: x1"})
    closed = [e for e in field(d2, "new_events")
              if field(e, "discrepancy_id") == vid and field(e, "action") == "closed"]
    assert len(closed) == 1
    assert field(closed[0], "note") == "source corrected: x1"


def test_closed_without_closing_notes(tmp_path):
    ledger, vid = _opened_ledger(tmp_path)
    d2 = detect(ledger, "2026-12-20T12:00:00Z", tmp_path, closing_notes=None)
    closed = [e for e in field(d2, "new_events")
              if field(e, "discrepancy_id") == vid and field(e, "action") == "closed"]
    assert len(closed) == 1
    assert field(closed[0], "note") == "no longer observed"


def test_correction_conflict_from_dispute(tmp_path):
    disputes = [{
        "claim_key": KEY,
        "source_id": "b.eml",
        "corrections": [
            {"correction_id": "x1", "actor": "person:ann", "at": "2026-04-20T09:00:00Z",
             "note": "invoice", "value": "1000"},
            {"correction_id": "x2", "actor": "person:bo", "at": "2026-04-22T09:00:00Z",
             "note": None, "value": "1200"},
        ],
    }]
    d = detect(first_ledger(), "2026-12-20T11:00:00Z", tmp_path, disputes=disputes)
    cs = find_disc(d, "correction_conflict", KEY)
    assert len(cs) == 1
    c = cs[0]
    assert field(c, "status") == "open"
    assert field(c, "discrepancy_id") == discrepancy_detector.discrepancy_id(
        "correction_conflict", KEY + "||x1|x2")
    assert list(field(c, "values")) == ["1000", "1200"]
    assert list(field(c, "source_ids")) == ["b.eml"]
    assert list(field(c, "observation_ids")) == [OB["observation_id"]]
    assert field(c, "suggested_check") == (
        "person:ann corrected this to 1000 on 2026-04-20 (invoice); person:bo corrected this to 1200 on "
        "2026-04-22. Settle it: withdraw one with factpull correct --withdraw ID."
    )


def test_entered_run_not_counted_as_pass(tmp_path):
    ledger = first_ledger()
    crun = {
        "run_id": "correction:x3",
        "kind": "correction",
        "source_id": "a.eml",
        "content_hash": "ha",
        "model": None,
        "prompt_version": None,
        "pass_no": 1,
        "output_digest": None,
        "started_at": "2026-12-20T10:30:00Z",
    }
    cfact = attr_fact("a.eml", "phase_two_value", "1500")
    cobs = make_obs(crun, cfact, "m1", {"entered_by": "person:liam"})
    ledger.runs.append(crun)
    ledger.observations.append(cobs)
    d = detect(ledger, "2026-12-20T11:00:00Z", tmp_path)

    p2 = find_claim(d, P2KEY)
    assert field(p2, "support") == 1
    assert field(p2, "runs") == 1
    assert field(p2, "entered") == 1

    v = find_claim(d, KEY)
    assert field(v, "runs") == 2
    assert field(v, "entered") == 0
    assert find_disc(d, "unstable", KEY) == []