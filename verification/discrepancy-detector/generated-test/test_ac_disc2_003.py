# hotdocs-criterion: sha256:fef99fee5cc24b204a4c54a4576acda65ff4c4f008722fc529b4ba6690276788
import hashlib
import importlib.util
import sys

import discrepancy_detector


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


FAKE_FACT_LEDGER = '''
import dataclasses
import hashlib
import json
import os
import re

FILES = ("runs.jsonl", "observations.jsonl", "audit.jsonl")


class LedgerError(Exception):
    pass


@dataclasses.dataclass(eq=True)
class Ledger:
    runs: list
    observations: list
    events: list


def normalize(text):
    if text is None:
        return ""
    return re.sub(r"\\s+", " ", str(text).casefold()).strip()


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


def _h16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    return _h16("|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest]))


def observation_id(run_id, fact):
    return _h16(run_id + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


def _read_file(path):
    out = []
    if not os.path.exists(path):
        return out
    with open(path, encoding="utf-8") as fh:
        for i, line in enumerate(fh, 1):
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                raise LedgerError(path + ":" + str(i))
            if not isinstance(rec, dict):
                raise LedgerError(path + ":" + str(i))
            out.append(rec)
    return out


def read(ledger_dir):
    return Ledger(*[_read_file(os.path.join(ledger_dir, f)) for f in FILES])


def append(ledger_dir, runs, observations, events):
    os.makedirs(ledger_dir, exist_ok=True)
    current = read(ledger_dir)
    have_runs = set(r["run_id"] for r in current.runs)
    have_obs = set(o["observation_id"] for o in current.observations)
    groups = [
        (FILES[0], [r for r in runs if r["run_id"] not in have_runs]),
        (FILES[1], [o for o in observations if o["observation_id"] not in have_obs]),
        (FILES[2], list(events)),
    ]
    for name, recs in groups:
        with open(os.path.join(ledger_dir, name), "a", encoding="utf-8") as fh:
            for rec in recs:
                fh.write(json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\\n")
'''


def h16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def ev(confidence=0.9):
    return {"source_id": "s", "location": None, "quote": "q", "confidence": confidence}


def attr_fact(name, value):
    return {
        "kind": "attribute", "entity_type": "decision", "entity_name": name,
        "attribute": "value", "value": value, "value_type": "string",
        "target_type": None, "target_name": None, "relation": None, "evidence": ev(),
    }


def entity_fact(etype, name, confidence=0.9):
    return {
        "kind": "entity", "entity_type": etype, "entity_name": name,
        "attribute": None, "value": None, "value_type": None,
        "target_type": None, "target_name": None, "relation": None, "evidence": ev(confidence),
    }


def rel_fact():
    return {
        "kind": "relationship", "entity_type": "decision", "entity_name": "Remove LCD",
        "attribute": None, "value": None, "value_type": None,
        "target_type": "decision", "target_name": "Basic LCD", "relation": "supersedes",
        "evidence": ev(),
    }


EVENT_KEYS = ("event_id", "at", "discrepancy_id", "action", "actor", "note", "value", "fingerprint")


def as_event_dict(e):
    return {k: field(e, k) for k in EVENT_KEYS}


def test_ac_disc2_003_status_and_audit_events(tmp_path):
    repo_root = tmp_path / "repo"
    dep_dir = repo_root / "gen" / "fact-ledger"
    dep_dir.mkdir(parents=True)
    dep_path = dep_dir / "fact_ledger.py"
    dep_path.write_text(FAKE_FACT_LEDGER, encoding="utf-8")
    fl = load_module(str(dep_path), "fact_ledger")

    def make_run(content_hash, pass_no, started_at, digest):
        rid = fl.run_id("s", content_hash, "m", "p", pass_no, digest)
        return {
            "run_id": rid, "kind": "extract", "source_id": "s", "content_hash": content_hash,
            "model": "m", "prompt_version": "p", "pass_no": pass_no,
            "output_digest": digest, "started_at": started_at,
        }

    def make_obs(run, fact):
        rid = run["run_id"]
        return {
            "observation_id": fl.observation_id(rid, fact), "run_id": rid,
            "claim_key": fl.claim_key(fact), "fact": fact, "message_id": None,
        }

    r0 = make_run("h0", 1, "2026-12-01T10:00:00Z", "d0")
    r1 = make_run("h1", 1, "2026-12-09T10:00:00Z", "d1")
    r2 = make_run("h1", 2, "2026-12-09T10:00:01Z", "d2")
    runs = [r0, r1, r2]

    o0 = make_obs(r0, attr_fact("Case thickness", "3 cm"))
    o1 = make_obs(r1, attr_fact("Case thickness", "2.5 cm"))
    o2 = make_obs(r2, attr_fact("case thickness", "2.5 cm"))
    o3 = make_obs(r1, entity_fact("action_item", "Write report"))
    o4 = make_obs(r1, attr_fact("Case thickness", "2 cm"))
    o5 = make_obs(r1, rel_fact())
    o6 = make_obs(r2, rel_fact())
    o7 = make_obs(r1, entity_fact("risk", "Yellow", 0.6))
    o8 = make_obs(r2, entity_fact("risk", "Yellow", 0.6))
    obs = [o0, o1, o2, o3, o4, o5, o6, o7, o8]

    current = {"s": "h1"}
    attr_key = o1["claim_key"]
    vc_id = h16("value_conflict|" + attr_key)
    un_id = h16("unstable|" + o3["claim_key"])
    sup_id = h16("superseded|" + o5["claim_key"])
    assert discrepancy_detector.discrepancy_id("value_conflict", attr_key) == vc_id

    # Step 1
    now1 = "2026-12-09T11:00:00Z"
    ledger = fl.Ledger(runs=list(runs), observations=list(obs), events=[])
    d1 = discrepancy_detector.detect(ledger, current, now=now1, repo_root=str(repo_root))
    events1 = list(field(d1, "new_events"))
    assert [(field(e, "action"), field(e, "discrepancy_id")) for e in events1] == [
        ("opened", vc_id), ("opened", un_id), ("accepted", sup_id),
    ]
    for e in events1:
        assert field(e, "actor") == "rule:detector"
        assert field(e, "at") == now1
        assert field(e, "event_id") == h16(field(e, "discrepancy_id") + "|" + field(e, "action") + "|" + now1)
    assert field(events1[0], "fingerprint") == "2 cm|2.5 cm"

    # Step 2
    now2 = "2026-12-09T13:00:00Z"
    resolved = {
        "event_id": h16(vc_id + "|resolved|2026-12-09T12:00:00Z"),
        "at": "2026-12-09T12:00:00Z", "discrepancy_id": vc_id, "action": "resolved",
        "actor": "person:liam", "note": None, "value": "2.5 cm", "fingerprint": "2 cm|2.5 cm",
    }
    events_so_far = [as_event_dict(e) for e in events1] + [resolved]
    obs2 = [o for o in obs if o is not o3]
    ledger2 = fl.Ledger(runs=list(runs), observations=list(obs2), events=list(events_so_far))
    d2 = discrepancy_detector.detect(ledger2, current, now=now2, repo_root=str(repo_root))

    vc2 = [d for d in field(d2, "discrepancies") if field(d, "discrepancy_id") == vc_id]
    assert len(vc2) == 1
    assert field(vc2[0], "status") == "resolved"
    claims2 = [c for c in field(d2, "claims") if field(c, "claim_key") == attr_key]
    assert len(claims2) == 1
    assert field(claims2[0], "current_value") == "2.5 cm"

    events2 = list(field(d2, "new_events"))
    assert len(events2) == 1
    e2 = events2[0]
    assert field(e2, "action") == "closed"
    assert field(e2, "discrepancy_id") == un_id
    assert field(e2, "note") == "no longer observed"
    assert field(e2, "fingerprint") is None

    # Step 3
    now3 = "2026-12-09T14:00:00Z"
    o9 = make_obs(r2, attr_fact("Case thickness", "4 cm"))
    obs3 = obs2 + [o9]
    events_so_far3 = events_so_far + [as_event_dict(e) for e in events2]
    ledger3 = fl.Ledger(runs=list(runs), observations=list(obs3), events=list(events_so_far3))
    d3 = discrepancy_detector.detect(ledger3, current, now=now3, repo_root=str(repo_root))

    vc3 = [d for d in field(d3, "discrepancies") if field(d, "discrepancy_id") == vc_id]
    assert len(vc3) == 1
    assert field(vc3[0], "status") == "open"
    assert list(field(vc3[0], "values")) == ["2 cm", "2.5 cm", "4 cm"]
    assert field(vc3[0], "opened_at") == now3

    events3 = list(field(d3, "new_events"))
    reopened = [
        e for e in events3
        if field(e, "action") == "reopened" and field(e, "discrepancy_id") == vc_id
    ]
    assert len(reopened) == 1
    assert field(reopened[0], "at") == now3