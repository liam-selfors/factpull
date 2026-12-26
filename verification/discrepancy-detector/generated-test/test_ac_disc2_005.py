# hotdocs-criterion: sha256:a18b300524326a1e54a30c41f3e06a5870e3f6a1e887afda20a0f44138073293
import dataclasses
import hashlib
import importlib.util
import json
import os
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


def _find_gen():
    try:
        here = Path(discrepancy_detector.__file__).resolve()
    except Exception:
        return None
    for p in here.parents:
        if p.name == "gen":
            return p
    return None


def _fact_ledger_path():
    candidates = []
    cwd_base = Path(os.getcwd()) / "gen" / "fact-ledger"
    candidates.append(cwd_base)
    gen = _find_gen()
    if gen is not None:
        candidates.append(gen / "fact-ledger")
    for base in candidates:
        flat = base / "fact_ledger.py"
        if flat.is_file():
            return flat
        pkg = base / "fact_ledger" / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


def _ledger_class():
    path = _fact_ledger_path()
    if path is not None:
        existing = sys.modules.get("fact_ledger")
        if existing is not None and getattr(existing, "__file__", None):
            try:
                if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
                    return existing.Ledger
            except OSError:
                pass
        try:
            return load_module(str(path), "fact_ledger").Ledger
        except Exception:
            pass

    @dataclasses.dataclass(eq=True)
    class Ledger:
        runs: list
        observations: list
        events: list

    return Ledger


def sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def claim_key(fact):
    if fact["kind"] == "entity":
        return "|".join(["entity", fact["entity_type"], normalize(fact["entity_name"])])
    if fact["kind"] == "attribute":
        return "|".join(
            ["attribute", fact["entity_type"], normalize(fact["entity_name"]), normalize(fact["attribute"])]
        )
    return "|".join(
        [
            "relationship",
            fact["entity_type"],
            normalize(fact["entity_name"]),
            normalize(fact["relation"]),
            fact["target_type"],
            normalize(fact["target_name"]),
        ]
    )


def run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    return sha16("|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest]))


def observation_id(rid, fact):
    return sha16(rid + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


def i(n):
    return discrepancy_detector.discrepancy_id("low_support", "entity|risk|" + n)


def make_run(source_id, content_hash, model, started_at, digest):
    rid = run_id(source_id, content_hash, model, "p", 1, digest)
    return {
        "run_id": rid,
        "kind": "extract",
        "source_id": source_id,
        "content_hash": content_hash,
        "model": model,
        "prompt_version": "p",
        "pass_no": 1,
        "output_digest": digest,
        "started_at": started_at,
    }


def attr_fact(source_id, value, confidence):
    return {
        "kind": "attribute",
        "entity_type": "decision",
        "entity_name": "Budget",
        "attribute": "amount",
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {"source_id": source_id, "location": None, "quote": "q", "confidence": confidence},
    }


def entity_fact(source_id, name, confidence):
    return {
        "kind": "entity",
        "entity_type": "risk",
        "entity_name": name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {"source_id": source_id, "location": None, "quote": "q", "confidence": confidence},
    }


def make_obs(run, fact):
    return {
        "observation_id": observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": claim_key(fact),
        "fact": fact,
        "message_id": None,
    }


def make_event(n, discrepancy_id, action, at, value=None, fingerprint="true"):
    return {
        "event_id": "ev" + str(n),
        "at": at,
        "discrepancy_id": discrepancy_id,
        "action": action,
        "actor": "rule:detector",
        "note": None,
        "value": value,
        "fingerprint": fingerprint,
    }


def test_ac_disc2_005_status_and_closing_events():
    Ledger = _ledger_class()

    ra = make_run("s", "h0", "m", "2026-12-09T09:00:00Z", "da")
    rb = make_run("s", "h1", "m", "2026-12-09T10:00:00Z", "db")
    rc = make_run("s", "h1", "m2", "2026-12-09T11:00:00Z", "dc")
    rt = make_run("t", "t1", "m", "2026-12-09T10:00:00Z", "dt")
    runs = [ra, rb, rc, rt]

    observations = [
        make_obs(ra, attr_fact("s", "5k", 0.9)),
        make_obs(rb, attr_fact("s", "9k", 0.9)),
        make_obs(rc, attr_fact("s", "7k", 0.9)),
        make_obs(rt, entity_fact("t", "Delay", 0.9)),
        make_obs(rc, entity_fact("s", "X", 0.5)),
        make_obs(rt, entity_fact("t", "Y", 0.5)),
        make_obs(rt, entity_fact("t", "Z", 0.5)),
    ]

    events = [
        make_event(1, i("x"), "opened", "2026-12-01T00:00:00Z"),
        make_event(2, i("y"), "opened", "2026-12-02T00:00:00Z"),
        make_event(3, i("z"), "opened", "2026-12-03T00:00:00Z"),
        make_event(4, i("z"), "resolved", "2026-12-04T00:00:00Z", value="true"),
        make_event(5, i("w"), "opened", "2026-12-05T00:00:00Z"),
        make_event(6, i("v"), "opened", "2026-12-06T00:00:00Z"),
        make_event(7, i("v"), "closed", "2026-12-07T00:00:00Z", fingerprint=None),
    ]

    ledger = Ledger(runs=runs, observations=observations, events=events)
    current = {"s": "h1", "t": "t1"}
    now = "2026-12-09T12:00:00Z"

    result = discrepancy_detector.detect(ledger, current, now=now)

    claims = list(field(result, "claims"))
    expected_claim = discrepancy_detector.Claim(
        claim_key="attribute|decision|budget|amount",
        kind="attribute",
        entity_type="decision",
        entity_name="Budget",
        subject="amount",
        target_name=None,
        current_value="7k",
        support=1,
        runs=1,
        first_seen="2026-12-09T09:00:00Z",
        last_seen="2026-12-09T11:00:00Z",
    )
    assert claims[0] == expected_claim

    assert [field(c, "entity_name") for c in claims] == ["Budget", "Delay", "X", "Y", "Z"]

    discrepancies = list(field(result, "discrepancies"))
    got = [
        (
            field(d, "discrepancy_id"),
            field(d, "kind"),
            field(d, "claim_key"),
            field(d, "status"),
            field(d, "opened_at"),
        )
        for d in discrepancies
    ]
    assert got == [
        (i("x"), "low_support", "entity|risk|x", "open", "2026-12-01T00:00:00Z"),
        (i("y"), "low_support", "entity|risk|y", "open", "2026-12-02T00:00:00Z"),
        (i("z"), "low_support", "entity|risk|z", "resolved", "2026-12-03T00:00:00Z"),
    ]

    new_events = list(field(result, "new_events"))
    assert len(new_events) == 1
    ev = new_events[0]
    assert field(ev, "discrepancy_id") == i("w")
    assert field(ev, "action") == "closed"
    assert field(ev, "actor") == "rule:detector"
    assert field(ev, "at") == now
    assert field(ev, "note") == "no longer observed"
    assert field(ev, "value") is None
    assert field(ev, "fingerprint") is None


def test_discrepancy_id_helper_matches_spec():
    assert i("x") == sha16("low_support|entity|risk|x")