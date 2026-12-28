# hotdocs-criterion: sha256:005251775fa7ec442b3c98318b547ca0de1cdf86865f6c2a56e48e0eb2bc9326
import dataclasses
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


def _gen_dir():
    try:
        here = Path(discrepancy_detector.__file__).resolve()
        for p in here.parents:
            if p.name == "gen":
                return p
    except Exception:
        pass
    cand = Path.cwd() / "gen"
    if cand.is_dir():
        return cand
    return None


def _repo_root():
    gen = _gen_dir()
    if gen is not None and (gen / "fact-ledger").is_dir():
        return str(gen.parent)
    return "."


def _fact_ledger():
    gen = _gen_dir()
    if gen is None:
        return None
    base = gen / "fact-ledger"
    if (base / "fact_ledger.py").is_file():
        path = base / "fact_ledger.py"
    elif (base / "fact_ledger" / "__init__.py").is_file():
        path = base / "fact_ledger" / "__init__.py"
    else:
        return None
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except Exception:
            pass
    try:
        return load_module(str(path), "fact_ledger")
    except Exception:
        return None


@dataclasses.dataclass(eq=True)
class _LocalLedger:
    runs: list
    observations: list
    events: list


def _make_ledger(runs, observations, events):
    fl = _fact_ledger()
    cls = getattr(fl, "Ledger", None) if fl is not None else None
    if cls is None:
        cls = _LocalLedger
    return cls(runs=list(runs), observations=list(observations), events=list(events))


def _normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def claim_key(fact):
    return "|".join(["attribute", fact["entity_type"], _normalize(fact["entity_name"]),
                     _normalize(fact["attribute"])])


def make_run(run_id, source_id, content_hash, started_at):
    return {
        "run_id": run_id,
        "kind": "extract",
        "source_id": source_id,
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": 1,
        "output_digest": "d-" + run_id,
        "started_at": started_at,
    }


def make_fact(source_id, value):
    return {
        "kind": "attribute",
        "entity_type": "project",
        "entity_name": "Alpha",
        "attribute": "cost",
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {"source_id": source_id, "location": None, "quote": "q", "confidence": 0.9},
    }


def make_obs(obs_id, run_id, source_id, message_id, value):
    fact = make_fact(source_id, value)
    return {
        "observation_id": obs_id,
        "run_id": run_id,
        "claim_key": claim_key(fact),
        "fact": fact,
        "message_id": message_id,
    }


CK = claim_key(make_fact("a", "1000"))
NAMES = {"pA": "Ann"}


def said_s():
    return {
        "a": {"a1": ["2024-01-05T10:00:00Z", "time", "pA"]},
        "b": {"b1": ["2024-03-02T10:00:00Z", "time", "pA"]},
    }


def base_runs():
    return [
        make_run("r1", "a", "ha", "2026-12-20T10:00:00Z"),
        make_run("r2", "b", "hb", "2026-12-20T10:00:00Z"),
    ]


def base_obs():
    return [
        make_obs("o1", "r1", "a", "a1", "1000"),
        make_obs("o2", "r2", "b", "b1", "2000"),
    ]


def resolved_event(event_id, did, value, fingerprint, at):
    return {
        "event_id": event_id,
        "at": at,
        "discrepancy_id": did,
        "action": "resolved",
        "actor": "person:liam",
        "note": None,
        "value": value,
        "fingerprint": fingerprint,
    }


def claim_of(detection, ck):
    for c in field(detection, "claims"):
        if field(c, "claim_key") == ck:
            return c
    raise AssertionError("claim not found: " + ck)


def discs_of(detection, ck, kind):
    return [
        d for d in field(detection, "discrepancies")
        if field(d, "claim_key") == ck and field(d, "kind") == kind
    ]


def run_detect(runs, obs, events, current, now, said):
    ledger = _make_ledger(runs, obs, events)
    return discrepancy_detector.detect(
        ledger, dict(current), now=now, said=said, names=dict(NAMES), repo_root=_repo_root()
    )


def first_step():
    current = {"a": "ha", "b": "hb"}
    det = run_detect(base_runs(), base_obs(), [], current, "2026-12-20T11:00:00Z", said_s())
    did_sup = discrepancy_detector.discrepancy_id("superseded", CK)
    accepted = [e for e in field(det, "new_events") if field(e, "discrepancy_id") == did_sup]
    return det, accepted


def _as_dict(event):
    if isinstance(event, dict):
        return dict(event)
    names = ["event_id", "at", "discrepancy_id", "action", "actor", "note", "value", "fingerprint"]
    return {n: getattr(event, n) for n in names}


def test_claim_key_matches_fact_ledger_when_available():
    fl = _fact_ledger()
    if fl is not None and hasattr(fl, "claim_key"):
        assert fl.claim_key(make_fact("a", "1000")) == CK


def test_superseded_accepted_with_speaker_check():
    det, accepted = first_step()
    sup = discs_of(det, CK, "superseded")
    assert len(sup) == 1
    assert field(sup[0], "status") == "accepted"
    assert field(sup[0], "suggested_check") == (
        "Ann gave 2000 on 2024-03-02, after 1000 on 2024-01-05. "
        "Confirm the earlier value no longer holds."
    )
    assert len(accepted) == 1


def test_resolution_chain_across_items():
    _, accepted = first_step()
    did_sup = discrepancy_detector.discrepancy_id("superseded", CK)
    did_vc = discrepancy_detector.discrepancy_id("value_conflict", CK)
    current = {"a": "ha", "b": "hb"}

    events = [_as_dict(e) for e in accepted] + [
        resolved_event("ev-res-sup", did_sup, "1500", "1000|2000", "2026-12-20T12:00:00Z")
    ]
    det2 = run_detect(base_runs(), base_obs(), events, current, "2026-12-20T13:00:00Z", said_s())
    assert field(claim_of(det2, CK), "current_value") == "1500"
    sup = discs_of(det2, CK, "superseded")
    assert len(sup) == 1
    assert field(sup[0], "status") == "resolved"

    runs3 = base_runs() + [make_run("r3", "c", "hc", "2026-12-21T09:00:00Z")]
    obs3 = base_obs() + [make_obs("o3", "r3", "c", "c1", "2500")]
    current3 = {"a": "ha", "b": "hb", "c": "hc"}
    said3 = said_s()
    said3["c"] = {"c1": ["2024-05-01T10:00:00Z", "time", "pA"]}
    det3 = run_detect(runs3, obs3, events, current3, "2026-12-21T10:00:00Z", said3)
    vc = discs_of(det3, CK, "value_conflict")
    assert len(vc) == 1
    assert field(vc[0], "status") == "open"
    assert field(vc[0], "suggested_check") == (
        "You resolved this to 1500 on 2026-12-20. A newer statement on 2024-05-01 says 2500."
    )
    assert field(claim_of(det3, CK), "current_value") == "1500"

    opened = [e for e in field(det3, "new_events") if field(e, "discrepancy_id") == did_vc]
    assert len(opened) == 1
    fp = field(opened[0], "fingerprint")
    events4 = events + [_as_dict(e) for e in opened] + [
        resolved_event("ev-res-vc", did_vc, "2500", fp, "2026-12-21T12:00:00Z")
    ]
    det4 = run_detect(runs3, obs3, events4, current3, "2026-12-21T13:00:00Z", said3)
    assert field(claim_of(det4, CK), "current_value") == "2500"
    assert not [d for d in discs_of(det4, CK, "value_conflict") if field(d, "status") == "open"]


def test_resolution_on_low_support_item_counts():
    _, accepted = first_step()
    did_low = discrepancy_detector.discrepancy_id("low_support", CK)
    events = [_as_dict(e) for e in accepted] + [
        resolved_event("ev-res-low", did_low, "1200", None, "2026-12-20T12:00:00Z")
    ]
    det = run_detect(
        base_runs(), base_obs(), events, {"a": "ha", "b": "hb"}, "2026-12-20T13:00:00Z", said_s()
    )
    assert field(claim_of(det, CK), "current_value") == "1200"