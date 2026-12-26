# hotdocs-criterion: sha256:3ee4fe74e4569aa64be62f064a1cc758501aad4f0291b11b1533a4a89cdf2048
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


KEY = "attribute|contract|alder|value"
P2KEY = "attribute|contract|alder|phase_two_value"
CURRENT = {"a.eml": "ha", "b.eml": "hb"}


def _h16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    return _h16("|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest]))


def _observation_id(run_id, fact):
    return _h16(run_id + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


def _claim_key(fact):
    return "|".join(["attribute", fact["entity_type"], fact["entity_name"].casefold().strip(),
                     fact["attribute"].casefold().strip()])


def attr_fact(source_id, attribute, value):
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
        "evidence": {"source_id": source_id, "location": None, "quote": "q", "confidence": 0.9},
    }


def make_run(source_id, content_hash):
    rid = _run_id(source_id, content_hash, "m", "p", 1, "digest-" + source_id)
    return {
        "run_id": rid,
        "kind": "extract",
        "source_id": source_id,
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": 1,
        "output_digest": "digest-" + source_id,
        "started_at": "2026-12-20T10:00:00Z",
    }


def make_obs(run, message_id, fact):
    return {
        "observation_id": _observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": _claim_key(fact),
        "fact": fact,
        "message_id": message_id,
    }


def base():
    ra = make_run("a.eml", "ha")
    rb = make_run("b.eml", "hb")
    oa = make_obs(ra, "m1", attr_fact("a.eml", "value", "1000"))
    ob = make_obs(rb, "m2", attr_fact("b.eml", "value", "10000"))
    return ra, rb, oa, ob


def ledger_of(runs, observations, events):
    return Ledger(runs=list(runs), observations=list(observations), events=list(events))


def find(discs, kind):
    return [d for d in discs if field(d, "kind") == kind]


def test_closing_note_from_correction(tmp_path):
    root = str(tmp_path)
    ra, rb, oa, ob = base()
    assert oa["claim_key"] == KEY
    led = ledger_of([ra, rb], [oa, ob], [])
    det = discrepancy_detector.detect(led, dict(CURRENT), now="2026-12-20T11:00:00Z", repo_root=root)
    vcs = [d for d in find(field(det, "discrepancies"), "value_conflict") if field(d, "claim_key") == KEY]
    assert len(vcs) == 1
    v = vcs[0]
    assert field(v, "status") == "open"
    vid = field(v, "discrepancy_id")
    assert vid == discrepancy_detector.discrepancy_id("value_conflict", KEY)
    opened = [e for e in field(det, "new_events")
              if field(e, "discrepancy_id") == vid and field(e, "action") == "opened"]
    assert len(opened) == 1
    opened_event = opened[0]
    if not isinstance(opened_event, dict):
        opened_event = {n: getattr(opened_event, n) for n in
                        ("event_id", "at", "discrepancy_id", "action", "actor", "note", "value", "fingerprint")}

    ob2 = copy.deepcopy(ob)
    ob2["fact"]["value"] = "1000"

    for notes, expected in (({KEY: "source corrected: x1"}, "source corrected: x1"), (None, "no longer observed")):
        led2 = ledger_of([ra, rb], [oa, ob2], [dict(opened_event)])
        det2 = discrepancy_detector.detect(led2, dict(CURRENT), now="2026-12-20T12:00:00Z",
                                           closing_notes=notes, repo_root=root)
        closed = [e for e in field(det2, "new_events")
                  if field(e, "discrepancy_id") == vid and field(e, "action") == "closed"]
        assert len(closed) == 1
        assert field(closed[0], "note") == expected


def test_correction_conflict_from_dispute(tmp_path):
    root = str(tmp_path)
    ra, rb, oa, ob = base()
    led = ledger_of([ra, rb], [oa, ob], [])
    disputes = [{
        "claim_key": KEY,
        "source_id": "b.eml",
        "corrections": [
            {"correction_id": "x1", "actor": "person:ann", "at": "2026-04-20T09:00:00Z", "note": "invoice",
             "value": "1000"},
            {"correction_id": "x2", "actor": "person:bo", "at": "2026-04-22T09:00:00Z", "note": None,
             "value": "1200"},
        ],
    }]
    det = discrepancy_detector.detect(led, dict(CURRENT), now="2026-12-20T11:00:00Z", disputes=disputes,
                                      repo_root=root)
    ccs = find(field(det, "discrepancies"), "correction_conflict")
    assert len(ccs) == 1
    c = ccs[0]
    assert field(c, "status") == "open"
    assert field(c, "claim_key") == KEY
    assert field(c, "discrepancy_id") == discrepancy_detector.discrepancy_id(
        "correction_conflict", KEY + "||x1|x2")
    assert list(field(c, "values")) == ["1000", "1200"]
    assert list(field(c, "source_ids")) == ["b.eml"]
    assert list(field(c, "observation_ids")) == [ob["observation_id"]]
    assert field(c, "suggested_check") == (
        "person:ann corrected this to 1000 on 2026-04-20 (invoice); person:bo corrected this to 1200 on "
        "2026-04-22. Settle it: withdraw one with factpull correct --withdraw ID.")


def test_entered_run_is_not_a_pass(tmp_path):
    root = str(tmp_path)
    ra, rb, oa, ob = base()
    rc = {
        "run_id": "correction:x3",
        "kind": "correction",
        "source_id": "a.eml",
        "content_hash": "ha",
        "model": None,
        "prompt_version": None,
        "pass_no": 1,
        "output_digest": "x3",
        "started_at": "2026-12-20T10:30:00Z",
    }
    fact = attr_fact("a.eml", "phase_two_value", "1500")
    oc = {
        "observation_id": _observation_id("correction:x3", fact),
        "run_id": "correction:x3",
        "claim_key": _claim_key(fact),
        "fact": fact,
        "message_id": "m1",
        "entered_by": "person:liam",
    }
    assert oc["claim_key"] == P2KEY
    led = ledger_of([ra, rb, rc], [oa, ob, oc], [])
    det = discrepancy_detector.detect(led, dict(CURRENT), now="2026-12-20T11:00:00Z", repo_root=root)
    claims = {field(c, "claim_key"): c for c in field(det, "claims")}
    p2 = claims[P2KEY]
    assert field(p2, "support") == 1
    assert field(p2, "runs") == 1
    assert field(p2, "entered") == 1
    v = claims[KEY]
    assert field(v, "runs") == 2
    assert field(v, "entered") == 0
    unstable = [d for d in find(field(det, "discrepancies"), "unstable") if field(d, "claim_key") == KEY]
    assert unstable == []