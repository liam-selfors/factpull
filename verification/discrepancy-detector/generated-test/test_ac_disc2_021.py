# hotdocs-criterion: sha256:555d6dc5360c08a00852abd220a64fbf359c51a9ae4ac9b53a7eadef3671995b
import dataclasses
import hashlib
import importlib.util
import json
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


@dataclasses.dataclass(eq=True)
class _LocalLedger:
    runs: list
    observations: list
    events: list


def _ledger_cls():
    try:
        here = Path(discrepancy_detector.__file__).resolve()
        candidates = []
        for parent in here.parents:
            if parent.name == "gen":
                candidates.append(parent)
                break
        candidates.append(Path.cwd() / "gen")
        for gen in candidates:
            base = gen / "fact-ledger"
            path = base / "fact_ledger.py"
            if not path.is_file():
                path = base / "fact_ledger" / "__init__.py"
            if not path.is_file():
                continue
            existing = sys.modules.get("fact_ledger")
            if existing is not None and getattr(existing, "__file__", None):
                try:
                    if Path(existing.__file__).resolve() == path.resolve():
                        return existing.Ledger
                except OSError:
                    pass
            return load_module(str(path), "fact_ledger").Ledger
    except Exception:
        pass
    return _LocalLedger


def make_ledger(runs, observations, events):
    cls = _ledger_cls()
    return cls(runs=runs, observations=observations, events=events)


def _norm(t):
    if t is None:
        return ""
    return " ".join(str(t).casefold().split())


def claim_key(fact):
    return "|".join(["attribute", fact["entity_type"], _norm(fact["entity_name"]), _norm(fact["attribute"])])


def run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    text = "|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest])
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def observation_id(rid, fact):
    text = rid + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


KEY = "attribute|contract|alder|value"
P2_KEY = "attribute|contract|alder|phase_two_value"
STARTED = "2026-12-20T10:00:00Z"
CURRENT = {"a.eml": "ha", "b.eml": "hb"}


def did(kind, key):
    return hashlib.sha256((kind + "|" + key).encode("utf-8")).hexdigest()[:16]


def make_fact(entity_type, attribute, value, source_id):
    return {
        "kind": "attribute",
        "entity_type": entity_type,
        "entity_name": "Alder",
        "attribute": attribute,
        "value": value,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {"source_id": source_id, "location": None, "quote": "q", "confidence": 0.9},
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
        "started_at": STARTED,
    }


def make_obs(run, fact, message_id):
    return {
        "observation_id": observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": claim_key(fact),
        "fact": fact,
        "message_id": message_id,
    }


def base():
    ra = make_run("a.eml", "ha", "da")
    rb = make_run("b.eml", "hb", "db")
    oa = make_obs(ra, make_fact("contract", "value", "1000", "a.eml"), "m1")
    ob = make_obs(rb, make_fact("contract", "value", "10000", "b.eml"), "m2")
    return ra, rb, oa, ob


def event_dict(ev):
    return {
        k: field(ev, k)
        for k in ("event_id", "at", "discrepancy_id", "action", "actor", "note", "value", "fingerprint")
    }


def test_closing_notes_and_value_conflict():
    ra, rb, oa, ob = base()
    ledger = make_ledger([ra, rb], [oa, ob], [])
    det = discrepancy_detector.detect(ledger, dict(CURRENT), now="2026-12-20T11:00:00Z")
    matches = [
        d for d in field(det, "discrepancies")
        if field(d, "kind") == "value_conflict" and field(d, "claim_key") == KEY
    ]
    assert len(matches) == 1
    v = matches[0]
    assert field(v, "status") == "open"
    vid = field(v, "discrepancy_id")
    opened = [
        e for e in field(det, "new_events")
        if field(e, "discrepancy_id") == vid and field(e, "action") == "opened"
    ]
    assert len(opened) == 1
    events = [event_dict(opened[0])]

    def run_second(ob_entity_type, closing_notes):
        new_fact = make_fact(ob_entity_type, "value", "1000", "b.eml")
        ob2 = {
            "observation_id": ob["observation_id"],
            "run_id": ob["run_id"],
            "claim_key": KEY,
            "fact": new_fact,
            "message_id": "m2",
        }
        ledger2 = make_ledger([ra, rb], [oa, ob2], list(events))
        det2 = discrepancy_detector.detect(
            ledger2, dict(CURRENT), now="2026-12-20T12:00:00Z", closing_notes=closing_notes,
        )
        closed = [
            e for e in field(det2, "new_events")
            if field(e, "discrepancy_id") == vid and field(e, "action") == "closed"
        ]
        assert len(closed) == 1
        return field(closed[0], "note")

    assert run_second("contract", {KEY: "source corrected: x1"}) == "source corrected: x1"
    assert run_second("contract", None) == "no longer observed"
    assert run_second(
        "project", {"attribute|project|alder|value": "source corrected: x1"}
    ) == "source corrected: x1"


def test_correction_conflict_from_disputes():
    ra, rb, oa, ob = base()
    ledger = make_ledger([ra, rb], [oa, ob], [])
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
    det = discrepancy_detector.detect(
        ledger, dict(CURRENT), now="2026-12-20T11:00:00Z", disputes=disputes,
    )
    cc = [d for d in field(det, "discrepancies") if field(d, "kind") == "correction_conflict"]
    assert len(cc) == 1
    d = cc[0]
    assert field(d, "status") == "open"
    assert field(d, "discrepancy_id") == did("correction_conflict", KEY + "||x1|x2")
    assert field(d, "claim_key") == KEY
    assert list(field(d, "values")) == ["1000", "1200"]
    assert list(field(d, "source_ids")) == ["b.eml"]
    assert list(field(d, "observation_ids")) == [ob["observation_id"]]
    assert field(d, "suggested_check") == (
        "person:ann corrected this to 1000 on 2026-04-20 (invoice); person:bo corrected this to 1200 on "
        "2026-04-22. Settle it: withdraw one with factpull correct --withdraw ID."
    )


def test_entered_run_not_counted_as_pass():
    ra, rb, oa, ob = base()
    rc = {
        "run_id": "correction:x3",
        "kind": "correction",
        "source_id": "a.eml",
        "content_hash": "ha",
        "model": None,
        "prompt_version": None,
        "pass_no": 0,
        "output_digest": "",
        "started_at": "2026-12-20T10:30:00Z",
    }
    fc = make_fact("contract", "phase_two_value", "1500", "a.eml")
    oc = {
        "observation_id": observation_id("correction:x3", fc),
        "run_id": "correction:x3",
        "claim_key": claim_key(fc),
        "fact": fc,
        "message_id": "m1",
        "entered_by": "person:liam",
    }
    assert oc["claim_key"] == P2_KEY
    ledger = make_ledger([ra, rb, rc], [oa, ob, oc], [])
    det = discrepancy_detector.detect(ledger, dict(CURRENT), now="2026-12-20T11:00:00Z")
    claims = {field(c, "claim_key"): c for c in field(det, "claims")}
    assert P2_KEY in claims
    p2 = claims[P2_KEY]
    assert field(p2, "support") == 1
    assert field(p2, "runs") == 1
    assert field(p2, "entered") == 1
    assert KEY in claims
    val = claims[KEY]
    assert field(val, "runs") == 2
    assert field(val, "entered") == 0
    unstable = [
        d for d in field(det, "discrepancies")
        if field(d, "kind") == "unstable" and field(d, "claim_key") == KEY
    ]
    assert unstable == []