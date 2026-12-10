"""Discrepancy Detector: finds where the facts in a fact ledger disagree."""

import hashlib
import importlib.util
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

KINDS = ("unstable", "value_conflict", "superseded", "low_support")

_ACTOR = "rule:detector"


@dataclass(eq=True)
class Detection:
    claims: list = field(default_factory=list)
    values: list = field(default_factory=list)
    discrepancies: list = field(default_factory=list)
    new_events: list = field(default_factory=list)


@dataclass(eq=True)
class Claim:
    claim_key: str
    kind: str
    entity_type: str
    entity_name: str
    subject: object
    target_name: object
    current_value: object
    support: int
    runs: int
    first_seen: str
    last_seen: str


@dataclass(eq=True)
class ClaimValue:
    claim_key: str
    value: str
    observations: int
    first_seen: str
    last_seen: str


@dataclass(eq=True)
class Discrepancy:
    discrepancy_id: str
    kind: str
    claim_key: str
    status: str
    values: list
    observation_ids: list
    source_ids: list
    suggested_check: str
    opened_at: object


def _g(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _tool_root():
    here = Path(__file__).resolve().parent
    for p in [here, *here.parents]:
        if p.name == "gen":
            return str(p.parent)
    return None


def _load_fact_ledger(repo_root):
    d = os.path.join(repo_root, "gen", "fact-ledger")
    if not os.path.isdir(d):
        d = os.path.join(_tool_root(), "gen", "fact-ledger")
    path = os.path.realpath(os.path.join(d, "fact_ledger.py"))
    mod = sys.modules.get("fact_ledger")
    mod_file = getattr(mod, "__file__", None)
    if mod_file and os.path.realpath(mod_file) == path:
        return mod
    spec = importlib.util.spec_from_file_location("fact_ledger", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["fact_ledger"] = mod
    spec.loader.exec_module(mod)
    return mod


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def discrepancy_id(kind, claim_key):
    return _sha16(kind + "|" + claim_key)


def _value(fl, fact):
    if _g(fact, "kind") == "attribute":
        v = _g(fact, "value")
        if isinstance(v, bool):
            return "true" if v else "false"
        return fl.normalize(str(v))
    return "true"


def _entity_key(fl, entity_type, entity_name):
    return fl.claim_key(
        {"kind": "entity", "entity_type": entity_type, "entity_name": entity_name}
    )


def detect(ledger, current, *, now, repo_root="."):
    fl = _load_fact_ledger(repo_root)
    runs = list(_g(ledger, "runs"))
    observations = list(_g(ledger, "observations"))
    events = list(_g(ledger, "events"))

    # Active runs.
    run_by_id = {}
    latest = {}
    for r in runs:
        run_by_id[_g(r, "run_id")] = r
        sid = _g(r, "source_id")
        if current.get(sid) == _g(r, "content_hash"):
            prev = latest.get(sid)
            if prev is None or _g(r, "started_at") >= _g(prev, "started_at"):
                latest[sid] = r
    active_run_ids = set()
    active_runs_by_source = {}
    for r in runs:
        sid = _g(r, "source_id")
        if current.get(sid) == _g(r, "content_hash"):
            best = latest[sid]
            if (_g(r, "model"), _g(r, "prompt_version")) == (
                _g(best, "model"),
                _g(best, "prompt_version"),
            ):
                rid = _g(r, "run_id")
                active_run_ids.add(rid)
                active_runs_by_source.setdefault(sid, set()).add(rid)

    def source_of(o):
        return _g(run_by_id[_g(o, "run_id")], "source_id")

    def started(o):
        return _g(run_by_id[_g(o, "run_id")], "started_at")

    # Group active observations by claim key, in order of first active observation.
    active_by_claim = {}
    for o in observations:
        if _g(o, "run_id") in active_run_ids:
            active_by_claim.setdefault(_g(o, "claim_key"), []).append(o)

    all_by_claim = {}
    for o in observations:
        key = _g(o, "claim_key")
        if key in active_by_claim:
            all_by_claim.setdefault(key, []).append(o)

    # Per-claim statistics.
    info = {}
    for key, act in active_by_claim.items():
        first = act[0]
        fact = _g(first, "fact")
        kind = _g(fact, "kind")
        subj_key = _g(first, "entity_key")
        if subj_key is None:
            subj_key = _entity_key(fl, _g(fact, "entity_type"), _g(fact, "entity_name"))
        tgt_key = None
        if kind == "relationship":
            tgt_key = _g(first, "target_key")
            if tgt_key is None:
                tgt_key = _entity_key(
                    fl, _g(fact, "target_type"), _g(fact, "target_name")
                )
        support = len({_g(o, "run_id") for o in act})
        group = set()
        for sid in {source_of(o) for o in act}:
            group |= active_runs_by_source[sid]
        n_runs = len(group)
        times = [started(o) for o in all_by_claim[key]]
        info[key] = {
            "first": first,
            "fact": fact,
            "kind": kind,
            "subj_key": subj_key,
            "tgt_key": tgt_key,
            "support": support,
            "runs": n_runs,
            "unstable": n_runs >= 2 and 0 < support < n_runs,
            "first_seen": min(times),
            "last_seen": max(times),
            "active": act,
        }

    # Values over all observations of the claimed keys.
    value_stats = {}
    for o in observations:
        key = _g(o, "claim_key")
        if key not in info:
            continue
        v = _value(fl, _g(o, "fact"))
        t = started(o)
        st = value_stats.get((key, v))
        if st is None:
            value_stats[(key, v)] = {"count": 1, "first": t, "last": t, "active": 0}
            st = value_stats[(key, v)]
        else:
            st["count"] += 1
            st["first"] = min(st["first"], t)
            st["last"] = max(st["last"], t)
        if _g(o, "run_id") in active_run_ids:
            st["active"] += 1

    values = [
        ClaimValue(key, v, st["count"], st["first"], st["last"])
        for (key, v), st in value_stats.items()
    ]

    # Last event per discrepancy id, and latest opened/reopened time.
    last_event = {}
    opened_time = {}
    for e in events:
        did = _g(e, "discrepancy_id")
        last_event[did] = e
        if _g(e, "action") in ("opened", "reopened"):
            opened_time[did] = _g(e, "at")

    new_events = []

    def make_event(did, action, fingerprint, note=None):
        ev = {
            "event_id": _sha16(did + "|" + action + "|" + now),
            "at": now,
            "discrepancy_id": did,
            "action": action,
            "actor": _ACTOR,
            "note": note,
            "value": None,
            "fingerprint": fingerprint,
        }
        new_events.append(ev)
        return ev

    discrepancies = []
    detected = set()
    conflict_resolved = {}

    for key, ci in info.items():
        act = ci["active"]
        fact = ci["fact"]
        kind = ci["kind"]
        first = ci["first"]
        q = _g(_g(_g(first, "fact"), "evidence"), "quote")
        s = source_of(first)
        act_values = sorted({_value(fl, _g(o, "fact")) for o in act})
        obs_ids = [_g(o, "observation_id") for o in act]
        source_ids = sorted({source_of(o) for o in act})

        found = []
        if ci["unstable"]:
            echoes = False
            if kind in ("attribute", "relationship"):
                for ek in (ci["subj_key"], ci["tgt_key"]):
                    if ek is not None and ek in info and info[ek]["unstable"]:
                        echoes = True
            if not echoes:
                found.append(
                    (
                        "unstable",
                        f'Seen in {ci["support"]} of {ci["runs"]} passes. '
                        f'Re-read "{q}" in {s} and confirm or reject: '
                        f'{_g(fact, "entity_type")} "{_g(fact, "entity_name")}".',
                    )
                )
        if kind == "attribute" and len(act_values) >= 2:
            found.append(
                (
                    "value_conflict",
                    f'Values differ: {" / ".join(act_values)}. '
                    "Check the quoted evidence and resolve to one value.",
                )
            )
        if kind == "relationship" and _g(fact, "relation") == "supersedes":
            found.append(
                (
                    "superseded",
                    f'"{_g(fact, "entity_name")}" replaces "{_g(fact, "target_name")}". '
                    "Confirm the earlier decision no longer holds.",
                )
            )
        if not ci["unstable"] and len(act) == 1:
            c = _g(_g(_g(act[0], "fact"), "evidence"), "confidence")
            if c < 0.7:
                found.append(
                    ("low_support", f'One weak sighting (confidence {c}). Confirm "{q}" in {s}.')
                )

        fingerprint = "|".join(act_values)
        for dkind, check in found:
            did = discrepancy_id(dkind, key)
            detected.add(did)
            last = last_event.get(did)
            opened_at = opened_time.get(did)
            if last is None:
                action = "accepted" if dkind == "superseded" else "opened"
                make_event(did, action, fingerprint)
                status = "open" if action == "opened" else "accepted"
                if action == "opened":
                    opened_at = now
            else:
                last_action = _g(last, "action")
                if last_action == "closed":
                    make_event(did, "reopened", fingerprint)
                    status = "open"
                    opened_at = now
                elif last_action in ("resolved", "accepted"):
                    fp = _g(last, "fingerprint")
                    if fp is not None and fp != fingerprint:
                        make_event(did, "reopened", fingerprint)
                        status = "open"
                        opened_at = now
                    else:
                        status = last_action
                else:
                    status = "open"
            if dkind == "value_conflict" and status == "resolved":
                conflict_resolved[key] = _g(last, "value")
            discrepancies.append(
                Discrepancy(
                    did,
                    dkind,
                    key,
                    status,
                    list(act_values),
                    list(obs_ids),
                    list(source_ids),
                    check,
                    opened_at,
                )
            )

    for did, e in last_event.items():
        if _g(e, "action") in ("opened", "reopened") and did not in detected:
            make_event(did, "closed", None, note="no longer observed")

    claims = []
    for key, ci in info.items():
        fact = ci["fact"]
        if key in conflict_resolved:
            cur = conflict_resolved[key]
        else:
            cur = None
            best = 0
            for (k, v), st in value_stats.items():
                if k == key and st["active"] > best:
                    best = st["active"]
                    cur = v
        kind = ci["kind"]
        if kind == "attribute":
            subject = _g(fact, "attribute")
        elif kind == "relationship":
            subject = _g(fact, "relation")
        else:
            subject = None
        claims.append(
            Claim(
                key,
                kind,
                _g(fact, "entity_type"),
                _g(fact, "entity_name"),
                subject,
                _g(fact, "target_name"),
                cur,
                ci["support"],
                ci["runs"],
                ci["first_seen"],
                ci["last_seen"],
            )
        )

    return Detection(claims, values, discrepancies, new_events)
