# hotdocs-criterion: sha256:d8856aedd3989d6689848ac979be39721f5e57cae161c168b089f4555c466b42
import hashlib
import importlib.util
import sys
from pathlib import Path

import discrepancy_detector


EVENT_FIELDS = ("event_id", "at", "discrepancy_id", "action", "actor", "note", "value", "fingerprint")


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def load_fact_ledger():
    gen = next(p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen")
    base = gen / "fact-ledger"
    flat = base / "fact_ledger.py"
    path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "fact_ledger")


def sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def evidence(confidence=0.9):
    return {"source_id": "s", "location": None, "quote": "q", "confidence": confidence}


def attr_fact(entity_name, value):
    return {
        "kind": "attribute",
        "entity_type": "decision",
        "entity_name": entity_name,
        "attribute": "value",
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": evidence(),
    }


def entity_fact(entity_type, entity_name, confidence=0.9):
    return {
        "kind": "entity",
        "entity_type": entity_type,
        "entity_name": entity_name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": evidence(confidence),
    }


def rel_fact():
    return {
        "kind": "relationship",
        "entity_type": "decision",
        "entity_name": "Remove LCD",
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": "decision",
        "target_name": "Basic LCD",
        "relation": "supersedes",
        "evidence": evidence(),
    }


def run(run_id, content_hash, pass_no, started_at):
    return {
        "run_id": run_id,
        "kind": "extract",
        "source_id": "s",
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": pass_no,
        "output_digest": "d-" + run_id,
        "started_at": started_at,
    }


def obs(fl, oid, run_id, fact):
    return {
        "observation_id": oid,
        "run_id": run_id,
        "claim_key": fl.claim_key(fact),
        "fact": fact,
        "message_id": None,
    }


def as_event_dict(ev):
    return {name: field(ev, name) for name in EVENT_FIELDS}


def find_disc(detection, disc_id):
    found = [d for d in field(detection, "discrepancies") if field(d, "discrepancy_id") == disc_id]
    assert len(found) == 1, found
    return found[0]


def test_ac_disc2_003_status_and_audit_events(tmp_path):
    fl = load_fact_ledger()
    repo_root = str(tmp_path)

    runs = [
        run("r1", "h1", 1, "2026-12-09T10:00:00Z"),
        run("r2", "h1", 2, "2026-12-09T10:00:01Z"),
        run("r0", "h0", 1, "2026-12-01T10:00:00Z"),
    ]
    o0 = obs(fl, "o0", "r0", attr_fact("Case thickness", "3 cm"))
    o1 = obs(fl, "o1", "r1", attr_fact("Case thickness", "2.5 cm"))
    o2 = obs(fl, "o2", "r2", attr_fact("case thickness", "2.5 cm"))
    o3 = obs(fl, "o3", "r1", entity_fact("action_item", "Write report"))
    o4 = obs(fl, "o4", "r1", attr_fact("Case thickness", "2 cm"))
    o5 = obs(fl, "o5", "r1", rel_fact())
    o6 = obs(fl, "o6", "r2", rel_fact())
    o7 = obs(fl, "o7", "r1", entity_fact("risk", "Yellow", 0.6))
    o8 = obs(fl, "o8", "r2", entity_fact("risk", "Yellow", 0.6))
    observations = [o0, o1, o2, o3, o4, o5, o6, o7, o8]
    current = {"s": "h1"}

    attr_key = o1["claim_key"]
    assert attr_key == "attribute|decision|case thickness|value"
    report_key = o3["claim_key"]
    rel_key = o5["claim_key"]

    vc_id = sha16("value_conflict|" + attr_key)
    unstable_id = sha16("unstable|" + report_key)
    superseded_id = sha16("superseded|" + rel_key)
    assert discrepancy_detector.discrepancy_id("value_conflict", attr_key) == vc_id

    # Step 1
    now1 = "2026-12-09T11:00:00Z"
    ledger1 = fl.Ledger(runs=list(runs), observations=list(observations), events=[])
    det1 = discrepancy_detector.detect(ledger1, current, now=now1, repo_root=repo_root)
    events1 = list(field(det1, "new_events"))
    assert [(field(e, "discrepancy_id"), field(e, "action")) for e in events1] == [
        (vc_id, "opened"),
        (unstable_id, "opened"),
        (superseded_id, "accepted"),
    ]
    for e in events1:
        assert field(e, "actor") == "rule:detector"
        assert field(e, "at") == now1
        assert field(e, "event_id") == sha16(
            field(e, "discrepancy_id") + "|" + field(e, "action") + "|" + now1
        )
    assert field(events1[0], "fingerprint") == "2 cm|2.5 cm"

    # Step 2
    resolved = {
        "event_id": sha16(vc_id + "|resolved|2026-12-09T12:00:00Z"),
        "at": "2026-12-09T12:00:00Z",
        "discrepancy_id": vc_id,
        "action": "resolved",
        "actor": "person:reviewer",
        "note": None,
        "value": "2.5 cm",
        "fingerprint": "2 cm|2.5 cm",
    }
    events = [as_event_dict(e) for e in events1] + [resolved]
    observations2 = [o for o in observations if o["observation_id"] != "o3"]
    now2 = "2026-12-09T13:00:00Z"
    ledger2 = fl.Ledger(runs=list(runs), observations=list(observations2), events=list(events))
    det2 = discrepancy_detector.detect(ledger2, current, now=now2, repo_root=repo_root)

    assert field(find_disc(det2, vc_id), "status") == "resolved"
    claims = [c for c in field(det2, "claims") if field(c, "claim_key") == attr_key]
    assert len(claims) == 1
    assert field(claims[0], "current_value") == "2.5 cm"

    events2 = list(field(det2, "new_events"))
    assert len(events2) == 1
    closed = events2[0]
    assert field(closed, "action") == "closed"
    assert field(closed, "discrepancy_id") == unstable_id
    assert field(closed, "note") == "no longer observed"
    assert field(closed, "fingerprint") is None

    # Step 3
    o9 = obs(fl, "o9", "r2", attr_fact("Case thickness", "4 cm"))
    observations3 = observations2 + [o9]
    events3_in = events + [as_event_dict(e) for e in events2]
    now3 = "2026-12-09T14:00:00Z"
    ledger3 = fl.Ledger(runs=list(runs), observations=list(observations3), events=list(events3_in))
    det3 = discrepancy_detector.detect(ledger3, current, now=now3, repo_root=repo_root)

    vc3 = find_disc(det3, vc_id)
    assert field(vc3, "status") == "open"
    assert list(field(vc3, "values")) == ["2 cm", "2.5 cm", "4 cm"]
    assert field(vc3, "opened_at") == now3
    events3 = list(field(det3, "new_events"))
    assert any(
        field(e, "discrepancy_id") == vc_id and field(e, "action") == "reopened" for e in events3
    ), [as_event_dict(e) for e in events3]