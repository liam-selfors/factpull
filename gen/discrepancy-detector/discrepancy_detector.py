"""Discrepancy detector: finds where the facts in the ledger disagree."""

import hashlib
import importlib.util
import os
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

KINDS = ("unstable", "value_conflict", "superseded", "low_support", "dropped", "contradiction")

_DEP_SLUG = "fact-ledger"
_DEP_MODULE = "fact_ledger"
_ACTOR = "rule:detector"


@dataclass(eq=True)
class Detection:
    claims: list
    values: list
    discrepancies: list
    new_events: list


@dataclass(eq=True)
class Claim:
    claim_key: str
    kind: str
    entity_type: str
    entity_name: str
    subject: object
    target_name: object
    current_value: str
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


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def discrepancy_id(kind, claim_key):
    return _sha16(kind + "|" + claim_key)


def _g(obj, key):
    return obj[key] if isinstance(obj, dict) else getattr(obj, key)


def _tool_root():
    here = Path(__file__).resolve()
    return next(d.parent for d in here.parents if d.name == "gen")


def _load(repo_root):
    sub = os.path.join("gen", _DEP_SLUG)
    directory = os.path.join(str(repo_root), sub)
    if not os.path.isdir(directory):
        directory = os.path.join(str(_tool_root()), sub)
    path = os.path.realpath(os.path.join(directory, _DEP_MODULE + ".py"))
    existing = sys.modules.get(_DEP_MODULE)
    if os.path.realpath(getattr(existing, "__file__", None) or "") == path:
        return existing
    spec = importlib.util.spec_from_file_location(_DEP_MODULE, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[_DEP_MODULE] = module
    spec.loader.exec_module(module)
    return module


def _ver(run):
    return (run["content_hash"], run["model"], run["prompt_version"])


def _latest(runs, pred):
    best = {}
    for r in runs:
        s = r["source_id"]
        if pred(r) and (s not in best or r["started_at"] >= best[s]["started_at"]):
            best[s] = r
    return best


def _top(counts):
    return min(counts, key=lambda v: (-counts[v], v))


def _label(c):
    text = f'{c.entity_type} "{c.entity_name}"'
    if c.kind == "attribute":
        text += f": {c.subject} = {c.current_value}"
    if c.kind == "relationship":
        text += f' {c.subject} "{c.target_name}"'
    return text


def detect(ledger, current, *, now, contradictions=(), repo_root="."):
    fl = _load(repo_root)
    normalize = getattr(fl, "normalize")
    ckey = getattr(fl, "claim_key")

    runs = list(_g(ledger, "runs"))
    observations = list(_g(ledger, "observations"))
    events = list(_g(ledger, "events"))
    run_by_id = {r["run_id"]: r for r in runs}

    def source(o):
        return run_by_id[o["run_id"]]["source_id"]

    def started(o):
        return run_by_id[o["run_id"]]["started_at"]

    def val(o):
        f = o["fact"]
        return normalize(str(f["value"])) if f["kind"] == "attribute" else "true"

    def subject_key(o):
        f = o["fact"]
        return o.get("entity_key") or ckey(
            {"kind": "entity", "entity_type": f["entity_type"], "entity_name": f["entity_name"]})

    def target_key(o):
        f = o["fact"]
        return o.get("target_key") or ckey(
            {"kind": "entity", "entity_type": f["target_type"], "entity_name": f["target_name"]})

    def echoes(kind, o, bad):
        return kind != "entity" and (
            subject_key(o) in bad or (kind == "relationship" and target_key(o) in bad))

    # Active runs.
    latest = _latest(runs, lambda r: current.get(r["source_id"]) == r["content_hash"])
    active_by_source = {}
    for r in runs:
        s = r["source_id"]
        if s in latest and _ver(r) == _ver(latest[s]):
            active_by_source.setdefault(s, []).append(r["run_id"])
    active = {rid for rids in active_by_source.values() for rid in rids}

    act = [o for o in observations if o["run_id"] in active]
    by_key_act = {}
    for o in act:
        by_key_act.setdefault(o["claim_key"], []).append(o)
    by_key_all = {}
    for o in observations:
        by_key_all.setdefault(o["claim_key"], []).append(o)

    def seen(key):
        times = [started(o) for o in by_key_all[key]]
        return min(times), max(times)

    def subject_of(f):
        return f.get({"attribute": "attribute", "relationship": "relation"}.get(f["kind"], ""))

    def make_claim(key, f, current_value, support, nruns):
        first, last = seen(key)
        return Claim(key, f["kind"], f["entity_type"], f["entity_name"], subject_of(f),
                     f.get("target_name"), current_value, support, nruns, first, last)

    claims = []
    for key, obs in by_key_act.items():
        sources = {source(o) for o in obs}
        claims.append(make_claim(
            key, obs[0]["fact"], _top(Counter(val(o) for o in obs)),
            len({o["run_id"] for o in obs}),
            sum(len(active_by_source[s]) for s in sources)))

    # Dropped claims.
    prev_latest = _latest(
        runs, lambda r: r["source_id"] in latest and r["content_hash"] != current[r["source_id"]])
    prev_runs = {r["run_id"]: r["source_id"] for r in runs
                 if r["source_id"] in prev_latest and _ver(r) == _ver(prev_latest[r["source_id"]])}
    prev_count = Counter(prev_runs.values())
    prev_seen = {}
    for o in observations:
        if o["run_id"] in prev_runs and o["claim_key"] not in by_key_act:
            prev_seen.setdefault((o["claim_key"], prev_runs[o["run_id"]]), []).append(o)
    dropped = {}
    for (key, s), obs in prev_seen.items():
        if key not in dropped and len({o["run_id"] for o in obs}) == prev_count[s]:
            dropped[key] = (s, obs)
    for key, (s, obs) in dropped.items():
        claims.append(make_claim(key, obs[0]["fact"], _top(Counter(val(o) for o in obs)),
                                 0, len(active_by_source[s])))
    claim_by_key = {c.claim_key: c for c in claims}

    # Values.
    grouped = {}
    for o in observations:
        if o["claim_key"] in claim_by_key:
            grouped.setdefault((o["claim_key"], val(o)), []).append(started(o))
    values = [ClaimValue(k, v, len(ts), min(ts), max(ts)) for (k, v), ts in grouped.items()]

    # Status bookkeeping.
    last = {}
    opened_at = {}
    for e in events:
        last[e["discrepancy_id"]] = e
        if e["action"] in ("opened", "reopened"):
            opened_at[e["discrepancy_id"]] = e["at"]
    new_events = []

    def emit(did, action, fingerprint, note=None):
        new_events.append({
            "event_id": _sha16(did + "|" + action + "|" + now),
            "at": now,
            "discrepancy_id": did,
            "action": action,
            "actor": _ACTOR,
            "note": note,
            "value": None,
            "fingerprint": fingerprint,
        })
        if action in ("opened", "reopened"):
            opened_at[did] = now

    discrepancies = []

    def add(kind, key, vals, obs, check, did):
        fp = "|".join(vals)
        e = last.get(did)
        if e is None:
            action = "accepted" if kind == "superseded" else "opened"
            emit(did, action, fp)
            status = "accepted" if kind == "superseded" else "open"
        elif e["action"] == "closed" or (
                e["action"] in ("resolved", "accepted")
                and e["fingerprint"] is not None and e["fingerprint"] != fp):
            emit(did, "reopened", fp)
            status = "open"
        elif e["action"] in ("resolved", "accepted"):
            status = e["action"]
        else:
            status = "open"
        d = Discrepancy(did, kind, key, status, vals, [o["observation_id"] for o in obs],
                        sorted({source(o) for o in obs}), check, opened_at.get(did))
        discrepancies.append(d)
        return d

    unstable = {c.claim_key for c in claims if 0 < c.support < c.runs}
    for c in claims:
        if c.claim_key in dropped:
            continue
        obs = by_key_act[c.claim_key]
        o0 = obs[0]
        ev = o0["fact"]["evidence"]
        q, s = ev["quote"], source(o0)
        vals = sorted({val(o) for o in obs})
        if c.claim_key in unstable and not echoes(c.kind, o0, unstable):
            add("unstable", c.claim_key, vals, obs,
                f'Seen in {c.support} of {c.runs} passes. Re-read "{q}" in {s} and confirm or reject: '
                f'{c.entity_type} "{c.entity_name}".',
                discrepancy_id("unstable", c.claim_key))
        if c.kind == "attribute" and len(vals) >= 2:
            did = discrepancy_id("value_conflict", c.claim_key)
            d = add("value_conflict", c.claim_key, vals, obs,
                    f'Values differ: {" / ".join(vals)}. Check the quoted evidence and resolve to one value.',
                    did)
            if d.status == "resolved":
                c.current_value = last[did]["value"]
        if c.kind == "relationship" and c.subject == "supersedes":
            add("superseded", c.claim_key, vals, obs,
                f'"{c.entity_name}" replaces "{c.target_name}". Confirm the earlier decision no longer holds.',
                discrepancy_id("superseded", c.claim_key))
        if c.claim_key not in unstable and len(obs) == 1 and ev["confidence"] < 0.7:
            add("low_support", c.claim_key, vals, obs,
                f'One weak sighting (confidence {ev["confidence"]}). Confirm "{q}" in {s}.',
                discrepancy_id("low_support", c.claim_key))

    for key, (s, obs) in dropped.items():
        o0 = obs[0]
        if echoes(claim_by_key[key].kind, o0, dropped):
            continue
        q = o0["fact"]["evidence"]["quote"]
        add("dropped", key, sorted({val(o) for o in obs}), obs,
            f'Seen in every pass of the previous version of {s} but in none of the current one. '
            f'Check whether "{q}" was removed or missed.',
            discrepancy_id("dropped", key))

    order = {c.claim_key: i for i, c in enumerate(claims)}
    given = set()
    for a, b in contradictions:
        pair = frozenset((a, b))
        if a in order and b in order and a != b and pair not in given:
            given.add(pair)
            first, second = sorted((a, b), key=order.__getitem__)
            l1, l2 = _label(claim_by_key[first]), _label(claim_by_key[second])
            add("contradiction", first, sorted([l1, l2]),
                [o for o in act if o["claim_key"] in pair],
                f"These claims disagree: {l1} / {l2}. Check which one holds now.",
                discrepancy_id("contradiction", first + "||" + second))

    detected = {d.discrepancy_id for d in discrepancies}
    for did, e in last.items():
        if e["action"] in ("opened", "reopened") and did not in detected:
            emit(did, "closed", None, "no longer observed")

    return Detection(claims, values, discrepancies, new_events)
