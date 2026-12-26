# hotdocs-criterion: sha256:4fbc343f79b8cd47080d0d8a75b32506ee9a3aa73fc97f84fce6073f205f54ca
import hashlib
import importlib.util
import sys
from pathlib import Path

import discrepancy_detector


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _fact_ledger():
    gen = next(p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen")
    base = gen / "fact-ledger"
    path = base / "fact_ledger.py" if (base / "fact_ledger.py").is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "fact_ledger")


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _evidence(confidence=0.9):
    return {"source_id": "s", "location": None, "quote": "q", "confidence": confidence}


def _attr(entity_name, value):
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
        "evidence": _evidence(),
    }


def _entity(entity_type, entity_name, confidence=0.9):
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
        "evidence": _evidence(confidence),
    }


def _rel():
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
        "evidence": _evidence(),
    }


def _event_dict(ev):
    return {
        name: field(ev, name)
        for name in ("event_id", "at", "discrepancy_id", "action", "actor", "note", "value", "fingerprint")
    }


def test_ac_disc2_003_status_and_audit_events(tmp_path):
    fl = _fact_ledger()
    repo_root = str(tmp_path)

    def make_run(content_hash, pass_no, started_at, digest):
        rid = fl.run_id("s", content_hash, "m", "p", pass_no, digest)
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

    r1 = make_run("h1", 1, "2026-12-09T10:00:00Z", "d1")
    r2 = make_run("h1", 2, "2026-12-09T10:00:01Z", "d2")
    r0 = make_run("h0", 1, "2026-12-01T10:00:00Z", "d0")
    runs = [r1, r2, r0]

    def make_obs(run, fact):
        return {
            "observation_id": fl.observation_id(run["run_id"], fact),
            "run_id": run["run_id"],
            "claim_key": fl.claim_key(fact),
            "fact": fact,
            "message_id": None,
        }

    o0 = make_obs(r0, _attr("Case thickness", "3 cm"))
    o1 = make_obs(r1, _attr("Case thickness", "2.5 cm"))
    o2 = make_obs(r2, _attr("case thickness", "2.5 cm"))
    o3 = make_obs(r1, _entity("action_item", "Write report"))
    o4 = make_obs(r1, _attr("Case thickness", "2 cm"))
    o5 = make_obs(r1, _rel())
    o6 = make_obs(r2, _rel())
    o7 = make_obs(r1, _entity("risk", "Yellow", 0.6))
    o8 = make_obs(r2, _entity("risk", "Yellow", 0.6))
    observations = [o0, o1, o2, o3, o4, o5, o6, o7, o8]

    key_attr = o1["claim_key"]
    key_unstable = o3["claim_key"]
    key_rel = o5["claim_key"]

    vc_id = _sha16("value_conflict|" + key_attr)
    un_id = _sha16("unstable|" + key_unstable)
    sup_id = _sha16("superseded|" + key_rel)
    assert discrepancy_detector.discrepancy_id("value_conflict", key_attr) == vc_id
    assert discrepancy_detector.discrepancy_id("unstable", key_unstable) == un_id
    assert discrepancy_detector.discrepancy_id("superseded", key_rel) == sup_id

    current = {"s": "h1"}

    # Step 1
    now1 = "2026-12-09T11:00:00Z"
    ledger1 = fl.Ledger(runs=list(runs), observations=list(observations), events=[])
    det1 = discrepancy_detector.detect(ledger1, current, now=now1, repo_root=repo_root)
    events1 = list(field(det1, "new_events"))

    expected = [(vc_id, "opened"), (un_id, "opened"), (sup_id, "accepted")]
    assert [(field(e, "discrepancy_id"), field(e, "action")) for e in events1] == expected
    for ev in events1:
        assert field(ev, "actor") == "rule:detector"
        assert field(ev, "at") == now1
        assert field(ev, "event_id") == _sha16(
            field(ev, "discrepancy_id") + "|" + field(ev, "action") + "|" + now1
        )
    assert field(events1[0], "fingerprint") == "2 cm|2.5 cm"

    # Step 2
    now2 = "2026-12-09T13:00:00Z"
    resolved = {
        "event_id": _sha16(vc_id + "|resolved|2026-12-09T12:00:00Z"),
        "at": "2026-12-09T12:00:00Z",
        "discrepancy_id": vc_id,
        "action": "resolved",
        "actor": "person:reviewer",
        "note": None,
        "value": "2.5 cm",
        "fingerprint": "2 cm|2.5 cm",
    }
    events_ledger2 = [_event_dict(e) for e in events1] + [resolved]
    observations2 = [o for o in observations if o is not o3]
    ledger2 = fl.Ledger(runs=list(runs), observations=list(observations2), events=list(events_ledger2))
    det2 = discrepancy_detector.detect(ledger2, current, now=now2, repo_root=repo_root)

    discs2 = {field(d, "discrepancy_id"): d for d in field(det2, "discrepancies")}
    assert vc_id in discs2
    assert field(discs2[vc_id], "status") == "resolved"
    claims2 = {field(c, "claim_key"): c for c in field(det2, "claims")}
    assert field(claims2[key_attr], "current_value") == "2.5 cm"

    events2 = list(field(det2, "new_events"))
    assert len(events2) == 1
    closed = events2[0]
    assert field(closed, "discrepancy_id") == un_id
    assert field(closed, "action") == "closed"
    assert field(closed, "note") == "no longer observed"
    assert field(closed, "fingerprint") is None

    # Step 3
    now3 = "2026-12-09T14:00:00Z"
    o9 = make_obs(r2, _attr("Case thickness", "4 cm"))
    observations3 = list(observations2) + [o9]
    events_ledger3 = list(events_ledger2) + [_event_dict(e) for e in events2]
    ledger3 = fl.Ledger(runs=list(runs), observations=observations3, events=events_ledger3)
    det3 = discrepancy_detector.detect(ledger3, current, now=now3, repo_root=repo_root)

    discs3 = {field(d, "discrepancy_id"): d for d in field(det3, "discrepancies")}
    assert vc_id in discs3
    vc3 = discs3[vc_id]
    assert field(vc3, "status") == "open"
    assert list(field(vc3, "values")) == ["2 cm", "2.5 cm", "4 cm"]
    assert field(vc3, "opened_at") == now3

    events3 = list(field(det3, "new_events"))
    reopened = [
        e for e in events3
        if field(e, "discrepancy_id") == vc_id and field(e, "action") == "reopened"
    ]
    assert len(reopened) == 1
    assert field(reopened[0], "at") == now3
    assert field(reopened[0], "actor") == "rule:detector"
    assert field(reopened[0], "event_id") == _sha16(vc_id + "|reopened|" + now3)