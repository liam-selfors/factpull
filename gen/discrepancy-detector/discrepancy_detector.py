"""Discrepancy detector: finds where the facts in the ledger disagree."""

import hashlib
import importlib.util
import os
import sys
from dataclasses import dataclass
from pathlib import Path

KINDS = ("unstable", "value_conflict", "superseded", "low_support", "dropped", "contradiction", "cross_source")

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


def _get(obj, name):
    if isinstance(obj, dict):
        return obj.get(name)
    return getattr(obj, name, None)


def _tool_root():
    for p in Path(__file__).resolve().parents:
        if p.name == "gen":
            return p.parent


def _load_fact_ledger(repo_root):
    d = os.path.join(repo_root, "gen", "fact-ledger")
    if not os.path.isdir(d):
        d = os.path.join(str(_tool_root()), "gen", "fact-ledger")
    path = os.path.realpath(os.path.join(d, "fact_ledger.py"))
    mod = sys.modules.get("fact_ledger")
    if mod is not None and os.path.realpath(getattr(mod, "__file__", None) or "") == path:
        return mod
    spec = importlib.util.spec_from_file_location("fact_ledger", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["fact_ledger"] = mod
    spec.loader.exec_module(mod)
    return mod


def _hash16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def discrepancy_id(kind, claim_key):
    return _hash16(kind + "|" + claim_key)


def _latest(runs):
    latest = None
    for r in runs:
        if latest is None or _get(r, "started_at") >= _get(latest, "started_at"):
            latest = r
    return latest


def _mp(run):
    return (_get(run, "model"), _get(run, "prompt_version"))


def _pick(counts):
    return min(counts.items(), key=lambda kv: (-kv[1], kv[0]))[0]


def detect(ledger, current, *, now, contradictions=(), cross_source=(), repo_root="."):
    fl = _load_fact_ledger(repo_root)
    runs = list(_get(ledger, "runs"))
    observations = list(_get(ledger, "observations"))
    events = list(_get(ledger, "events"))
    run_by_id = {_get(r, "run_id"): r for r in runs}

    # Active runs.
    active_ids = set()
    active_by_source = {}
    for source, chash in current.items():
        hashed = [r for r in runs if _get(r, "source_id") == source and _get(r, "content_hash") == chash]
        latest = _latest(hashed)
        for r in hashed:
            if _mp(r) == _mp(latest):
                active_ids.add(_get(r, "run_id"))
                active_by_source.setdefault(source, []).append(_get(r, "run_id"))

    def run_of(o):
        return run_by_id[_get(o, "run_id")]

    def source_of(o):
        return _get(run_of(o), "source_id")

    def started(o):
        return _get(run_of(o), "started_at")

    def is_active(o):
        return _get(o, "run_id") in active_ids

    def value_of(o):
        fact = _get(o, "fact")
        if _get(fact, "kind") == "attribute":
            return fl.normalize(str(_get(fact, "value")))
        return "true"

    def subj_key(o):
        k = _get(o, "entity_key")
        if k is None:
            fact = _get(o, "fact")
            k = fl.claim_key({"kind": "entity", "entity_type": _get(fact, "entity_type"),
                              "entity_name": _get(fact, "entity_name")})
        return k

    def target_key(o):
        k = _get(o, "target_key")
        if k is None:
            fact = _get(o, "fact")
            k = fl.claim_key({"kind": "entity", "entity_type": _get(fact, "target_type"),
                              "entity_name": _get(fact, "target_name")})
        return k

    def quote(o):
        return _get(_get(_get(o, "fact"), "evidence"), "quote")

    def confidence(o):
        return _get(_get(_get(o, "fact"), "evidence"), "confidence")

    active_obs = {}
    all_obs = {}
    for o in observations:
        k = _get(o, "claim_key")
        all_obs.setdefault(k, []).append(o)
        if is_active(o):
            active_obs.setdefault(k, []).append(o)

    def make_claim(k, first, support, runs_n, counted):
        fact = _get(first, "fact")
        kind = _get(fact, "kind")
        subject = _get(fact, "attribute") if kind == "attribute" else _get(fact, "relation")
        counts = {}
        for o in counted:
            v = value_of(o)
            counts[v] = counts.get(v, 0) + 1
        seen = [started(o) for o in all_obs[k]]
        return Claim(k, kind, _get(fact, "entity_type"), _get(fact, "entity_name"), subject,
                     _get(fact, "target_name"), _pick(counts), support, runs_n, min(seen), max(seen))

    claims = {}
    first_obs = {}
    for k, aobs in active_obs.items():
        support = len({_get(o, "run_id") for o in aobs})
        sources = {source_of(o) for o in aobs}
        runs_n = sum(len(active_by_source[s]) for s in sources)
        claims[k] = make_claim(k, aobs[0], support, runs_n, aobs)
        first_obs[k] = aobs[0]

    # Dropped claims.
    prev_source = {}
    common = {}
    for source, chash in current.items():
        if not active_by_source.get(source):
            continue
        others = [r for r in runs if _get(r, "source_id") == source and _get(r, "content_hash") != chash]
        if not others:
            continue
        prev = _latest(others)
        prev_ids = [_get(r, "run_id") for r in others
                    if _get(r, "content_hash") == _get(prev, "content_hash") and _mp(r) == _mp(prev)]
        sets = []
        for rid in prev_ids:
            prev_source[rid] = source
            sets.append({_get(o, "claim_key") for o in observations if _get(o, "run_id") == rid})
        common[source] = set.intersection(*sets)

    dropped = {}
    dropped_src = {}
    for o in observations:
        s = prev_source.get(_get(o, "run_id"))
        k = _get(o, "claim_key")
        if k in common.get(s, ()) and k not in active_obs and dropped_src.setdefault(k, s) == s:
            dropped.setdefault(k, []).append(o)

    for k, pobs in dropped.items():
        claims[k] = make_claim(k, pobs[0], 0, len(active_by_source[dropped_src[k]]), pobs)
        first_obs[k] = pobs[0]

    claim_list = list(claims.values())
    claim_index = {k: i for i, k in enumerate(claims)}

    # Values.
    cvalues = {}
    for o in observations:
        k = _get(o, "claim_key")
        if k not in claims:
            continue
        v = value_of(o)
        t = started(o)
        cv = cvalues.get((k, v))
        if cv is None:
            cvalues[(k, v)] = ClaimValue(k, v, 1, t, t)
        else:
            cv.observations += 1
            cv.first_seen = min(cv.first_seen, t)
            cv.last_seen = max(cv.last_seen, t)

    # Status bookkeeping.
    last_event = {}
    open_at = {}
    for e in events:
        did = _get(e, "discrepancy_id")
        last_event[did] = e
        if _get(e, "action") in ("opened", "reopened"):
            open_at[did] = _get(e, "at")

    new_events = []
    discrepancies = []
    detected = set()

    def emit(did, action, fp, note=None):
        new_events.append({
            "event_id": _hash16(did + "|" + action + "|" + now),
            "at": now,
            "discrepancy_id": did,
            "action": action,
            "actor": _ACTOR,
            "note": note,
            "value": None,
            "fingerprint": fp,
        })

    def add(kind, key, did, values, obs_ids, source_ids, check):
        fp = "|".join(values)
        last = last_event.get(did)
        action = _get(last, "action")
        new = None
        if action is None:
            new = "accepted" if kind == "superseded" else "opened"
            status = "accepted" if kind == "superseded" else "open"
        elif action == "closed":
            new = "reopened"
            status = "open"
        elif action in ("resolved", "accepted"):
            efp = _get(last, "fingerprint")
            if efp is not None and efp != fp:
                new = "reopened"
                status = "open"
            else:
                status = action
        else:
            status = "open"
        if new is not None:
            emit(did, new, fp)
            if new != "accepted":
                open_at[did] = now
        detected.add(did)
        discrepancies.append(Discrepancy(did, kind, key, status, values, obs_ids, source_ids, check,
                                         open_at.get(did)))
        return status

    def label(k):
        c = claims[k]
        text = f'{c.entity_type} "{c.entity_name}"'
        if c.kind == "attribute":
            text += f": {c.subject} = {c.current_value}"
        elif c.kind == "relationship":
            text += f' {c.subject} "{c.target_name}"'
        return text

    def unstable_cond(c):
        return 0 < c.support < c.runs

    unstable_entity = {k for k in active_obs if claims[k].kind == "entity" and unstable_cond(claims[k])}

    for k, aobs in active_obs.items():
        c = claims[k]
        first = aobs[0]
        q = quote(first)
        s = source_of(first)
        vals = sorted({value_of(o) for o in aobs})
        ids = [_get(o, "observation_id") for o in aobs]
        srcs = sorted({source_of(o) for o in aobs})
        unstable = unstable_cond(c)
        echo = c.kind in ("attribute", "relationship") and (
            subj_key(first) in unstable_entity
            or (c.kind == "relationship" and target_key(first) in unstable_entity))
        if unstable and not echo:
            add("unstable", k, discrepancy_id("unstable", k), vals, ids, srcs,
                f'Seen in {c.support} of {c.runs} passes. Re-read "{q}" in {s} and confirm or reject: '
                f'{c.entity_type} "{c.entity_name}".')
        if c.kind == "attribute" and len(vals) >= 2:
            did = discrepancy_id("value_conflict", k)
            status = add("value_conflict", k, did, vals, ids, srcs,
                         f'Values differ: {" / ".join(vals)}. Check the quoted evidence and resolve to one value.')
            if status == "resolved":
                c.current_value = _get(last_event[did], "value")
        if c.kind == "relationship" and c.subject == "supersedes":
            add("superseded", k, discrepancy_id("superseded", k), vals, ids, srcs,
                f'"{c.entity_name}" replaces "{c.target_name}". Confirm the earlier decision no longer holds.')
        if not unstable and len(aobs) == 1 and confidence(first) < 0.7:
            add("low_support", k, discrepancy_id("low_support", k), vals, ids, srcs,
                f'One weak sighting (confidence {confidence(first)}). Confirm "{q}" in {s}.')

    dropped_entity = {k for k in dropped if claims[k].kind == "entity"}
    for k, pobs in dropped.items():
        c = claims[k]
        first = pobs[0]
        if c.kind in ("attribute", "relationship") and (
                subj_key(first) in dropped_entity
                or (c.kind == "relationship" and target_key(first) in dropped_entity)):
            continue
        vals = sorted({value_of(o) for o in pobs})
        ids = [_get(o, "observation_id") for o in pobs]
        srcs = sorted({source_of(o) for o in pobs})
        add("dropped", k, discrepancy_id("dropped", k), vals, ids, srcs,
            f"Seen in every pass of the previous version of {source_of(first)} but in none of the current one. "
            f'Check whether "{quote(first)}" was removed or missed.')

    # Contradictions.
    subj_of = {k: subj_key(o) for k, o in first_obs.items()}
    active_subjects = {k: {subj_key(o) for o in active_obs.get(k, [])} for k in claims}
    seen_pairs = set()
    best = {}
    for i, pair in enumerate(contradictions):
        a, b = pair
        if a not in claims or b not in claims or a == b:
            continue
        if subj_of[b] in active_subjects[a] or subj_of[a] in active_subjects[b]:
            continue
        u = frozenset((a, b))
        if u in seen_pairs:
            continue
        seen_pairs.add(u)
        g = frozenset((subj_of[a], subj_of[b]))
        n = (claims[a].kind == "attribute") + (claims[b].kind == "attribute")
        if g not in best or n > best[g][0]:
            best[g] = (n, i, a, b)
    for _n, _i, a, b in sorted(best.values(), key=lambda t: t[1]):
        first, second = sorted((a, b), key=claim_index.get)
        pair_obs = active_obs.get(first, []) + active_obs.get(second, [])
        pair_obs = [o for o in observations if any(o is p for p in pair_obs)]
        add("contradiction", first, discrepancy_id("contradiction", first + "||" + second),
            sorted([label(first), label(second)]),
            [_get(o, "observation_id") for o in pair_obs],
            sorted({source_of(o) for o in pair_obs}),
            f"These claims disagree: {label(first)} / {label(second)}. Check which one holds now.")

    # Cross-source findings.
    given = set()
    for f in cross_source:
        k = _get(f, "claim_key")
        if k not in claims:
            continue
        src = _get(f, "source_id")
        entity = _get(f, "entity")
        row = _get(f, "row")
        column = _get(f, "column")
        value = _get(f, "value")
        did = discrepancy_id("cross_source", k + "||" + src + "#" + entity + ":" + str(row))
        if did in given:
            continue
        given.add(did)
        lab = label(k)
        aobs = active_obs.get(k, [])
        add("cross_source", k, did, sorted([lab, f"{entity} row {row}: {column} = {value}"]),
            [_get(o, "observation_id") for o in aobs],
            sorted({source_of(o) for o in aobs} | {src}),
            f'The conversations say {lab}; {src} row {row} has {column} = "{value}". '
            f"Check which is right and correct the other.")

    for did, e in last_event.items():
        if _get(e, "action") in ("opened", "reopened") and did not in detected:
            emit(did, "closed", None, "no longer observed")

    return Detection(claim_list, list(cvalues.values()), discrepancies, new_events)
