# hotdocs-criterion: sha256:882c6babe3f2ddc51bdca92943dac655c8c1eb297d19d2fcc75408f7efb0c560
import copy
import dataclasses
import hashlib
import importlib.util
import sys
from pathlib import Path

import discrepancy_detector


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    try:
        here = Path(discrepancy_detector.__file__).resolve()
    except Exception:
        return None
    return next((p for p in here.parents if p.name == "gen"), None)


@dataclasses.dataclass(eq=True)
class _LocalLedger:
    runs: list
    observations: list
    events: list


def _ledger_class():
    gen = _gen_dir()
    if gen is None:
        return _LocalLedger
    base = gen / "fact-ledger"
    flat = base / "fact_ledger.py"
    pkg = base / "fact_ledger" / "__init__.py"
    path = flat if flat.is_file() else (pkg if pkg.is_file() else None)
    if path is None:
        return _LocalLedger
    try:
        existing = sys.modules.get("fact_ledger")
        if existing is not None and getattr(existing, "__file__", None) and \
                Path(existing.__file__).resolve() == path.resolve():
            return existing.Ledger
        return load_module(str(path), "fact_ledger").Ledger
    except Exception:
        return _LocalLedger


def _detect(ledger, current, now):
    gen = _gen_dir()
    if gen is not None:
        return discrepancy_detector.detect(ledger, current, now=now, repo_root=str(gen.parent))
    return discrepancy_detector.detect(ledger, current, now=now)


def sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def did(kind, claim_key):
    return sha16(kind + "|" + claim_key)


def run(run_id, content_hash, pass_no, started_at):
    return {
        "run_id": run_id,
        "kind": "extract",
        "source_id": "s",
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": pass_no,
        "output_digest": "d" + run_id,
        "started_at": started_at,
    }


def fact(kind, entity_type, entity_name, attribute=None, value=None, relation=None,
         target_type=None, target_name=None, confidence=0.9):
    return {
        "kind": kind,
        "entity_type": entity_type,
        "entity_name": entity_name,
        "attribute": attribute,
        "value": value,
        "value_type": "string" if kind == "attribute" else None,
        "target_type": target_type,
        "target_name": target_name,
        "relation": relation,
        "evidence": {"source_id": "s", "location": None, "quote": "q", "confidence": confidence},
    }


CK_THICK = "attribute|decision|case thickness|value"
CK_REPORT = "entity|action_item|write report"
CK_SUPER = "relationship|decision|remove lcd|supersedes|decision|basic lcd"
CK_YELLOW = "entity|risk|yellow"


def obs(oid, run_id, claim_key, f):
    return {"observation_id": oid, "run_id": run_id, "claim_key": claim_key, "fact": f, "message_id": None}


def thick(oid, run_id, name, value):
    return obs(oid, run_id, CK_THICK, fact("attribute", "decision", name, attribute="value", value=value))


def build_observations():
    return [
        thick("o0", "r0", "Case thickness", "3 cm"),
        thick("o1", "r1", "Case thickness", "2.5 cm"),
        thick("o2", "r2", "case thickness", "2.5 cm"),
        obs("o3", "r1", CK_REPORT, fact("entity", "action_item", "Write report")),
        thick("o4", "r1", "Case thickness", "2 cm"),
        obs("o5", "r1", CK_SUPER, fact("relationship", "decision", "Remove LCD", relation="supersedes",
                                       target_type="decision", target_name="Basic LCD")),
        obs("o6", "r2", CK_SUPER, fact("relationship", "decision", "Remove LCD", relation="supersedes",
                                       target_type="decision", target_name="Basic LCD")),
        obs("o7", "r1", CK_YELLOW, fact("entity", "risk", "Yellow", confidence=0.6)),
        obs("o8", "r2", CK_YELLOW, fact("entity", "risk", "Yellow", confidence=0.6)),
    ]


RUNS = [
    run("r1", "h1", 1, "2026-12-09T10:00:00Z"),
    run("r2", "h1", 2, "2026-12-09T10:00:01Z"),
    run("r0", "h0", 1, "2026-12-01T10:00:00Z"),
]

CURRENT = {"s": "h1"}

EVENT_KEYS = ("event_id", "at", "discrepancy_id", "action", "actor", "note", "value", "fingerprint")


def as_event_dict(ev):
    return {k: field(ev, k) for k in EVENT_KEYS}


def find_disc(detection, kind, claim_key):
    found = [d for d in field(detection, "discrepancies")
             if field(d, "kind") == kind and field(d, "claim_key") == claim_key]
    assert len(found) == 1, (kind, claim_key, field(detection, "discrepancies"))
    return found[0]


def find_claim(detection, claim_key):
    found = [c for c in field(detection, "claims") if field(c, "claim_key") == claim_key]
    assert found, claim_key
    return found[0]


def test_ac_disc2_003_status_and_audit_events():
    Ledger = _ledger_class()
    vc_id = did("value_conflict", CK_THICK)
    un_id = did("unstable", CK_REPORT)
    su_id = did("superseded", CK_SUPER)

    # Step 1
    observations = build_observations()
    ledger = Ledger(runs=copy.deepcopy(RUNS), observations=copy.deepcopy(observations), events=[])
    now1 = "2026-12-09T11:00:00Z"
    det1 = _detect(ledger, dict(CURRENT), now1)
    events1 = list(field(det1, "new_events"))
    got = [(field(e, "discrepancy_id"), field(e, "action")) for e in events1]
    assert got == [(vc_id, "opened"), (un_id, "opened"), (su_id, "accepted")]
    for e in events1:
        assert field(e, "actor") == "rule:detector"
        assert field(e, "at") == now1
        assert field(e, "event_id") == sha16(field(e, "discrepancy_id") + "|" + field(e, "action") + "|" + now1)
    assert field(events1[0], "fingerprint") == "2 cm|2.5 cm"

    # Step 2
    events = [as_event_dict(e) for e in events1]
    events.append({
        "event_id": sha16(vc_id + "|resolved|2026-12-09T12:00:00Z"),
        "at": "2026-12-09T12:00:00Z",
        "discrepancy_id": vc_id,
        "action": "resolved",
        "actor": "person:reviewer",
        "note": None,
        "value": "2.5 cm",
        "fingerprint": "2 cm|2.5 cm",
    })
    observations2 = [o for o in observations if o["observation_id"] != "o3"]
    ledger2 = Ledger(runs=copy.deepcopy(RUNS), observations=copy.deepcopy(observations2),
                     events=copy.deepcopy(events))
    now2 = "2026-12-09T13:00:00Z"
    det2 = _detect(ledger2, dict(CURRENT), now2)
    assert field(find_disc(det2, "value_conflict", CK_THICK), "status") == "resolved"
    assert field(find_claim(det2, CK_THICK), "current_value") == "2.5 cm"
    events2 = list(field(det2, "new_events"))
    assert len(events2) == 1
    closed = events2[0]
    assert field(closed, "action") == "closed"
    assert field(closed, "discrepancy_id") == un_id
    assert field(closed, "note") == "no longer observed"
    assert field(closed, "fingerprint") is None

    # Step 3
    events3 = events + [as_event_dict(e) for e in events2]
    observations3 = observations2 + [thick("o9", "r2", "Case thickness", "4 cm")]
    ledger3 = Ledger(runs=copy.deepcopy(RUNS), observations=copy.deepcopy(observations3),
                     events=copy.deepcopy(events3))
    now3 = "2026-12-09T14:00:00Z"
    det3 = _detect(ledger3, dict(CURRENT), now3)
    vc = find_disc(det3, "value_conflict", CK_THICK)
    assert field(vc, "status") == "open"
    assert list(field(vc, "values")) == ["2 cm", "2.5 cm", "4 cm"]
    assert field(vc, "opened_at") == now3
    reopened = [e for e in field(det3, "new_events")
                if field(e, "discrepancy_id") == vc_id and field(e, "action") == "reopened"]
    assert len(reopened) == 1