"""Discrepancy Detector: finds where the ledger's facts disagree."""

import hashlib
import importlib.util
import os
import sys
from dataclasses import dataclass

KINDS = ("unstable", "value_conflict", "superseded", "low_support", "dropped", "contradiction")

_DEP_SLUG = "fact-ledger"
_DEP_MODULE = "fact_ledger"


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
    current_value: object
    support: int
    runs: int
    first_seen: object
    last_seen: object


@dataclass(eq=True)
class ClaimValue:
    claim_key: str
    value: str
    observations: int
    first_seen: object
    last_seen: object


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


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _tool_root():
    here = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(here) != "gen":
        parent = os.path.dirname(here)
        if parent == here:
            break
        here = parent
    return os.path.dirname(here)


def _load_dependency(repo_root):
    directory = os.path.join(repo_root, "gen", _DEP_SLUG)
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), "gen", _DEP_SLUG)
    path = os.path.realpath(os.path.join(directory, _DEP_MODULE + ".py"))
    existing = sys.modules.get(_DEP_MODULE)
    existing_file = getattr(existing, "__file__", None)
    if existing_file and os.path.realpath(existing_file) == path:
        return existing
    spec = importlib.util.spec_from_file_location(_DEP_MODULE, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[_DEP_MODULE] = module
    spec.loader.exec_module(module)
    return module


def discrepancy_id(kind, claim_key):
    return hashlib.sha256((kind + "|" + claim_key).encode("utf-8")).hexdigest()[:16]


def _event_id(did, action, now):
    return hashlib.sha256((did + "|" + action + "|" + now).encode("utf-8")).hexdigest()[:16]


def _latest(runs):
    best = None
    for run in runs:
        if best is None or _get(run, "started_at") >= _get(best, "started_at"):
            best = run
    return best


def _mp(run):
    return (_get(run, "model"), _get(run, "prompt_version"))


def _majority(values):
    counts = {}
    for value in values:
        counts[value] = counts.get(value, 0) + 1
    return min(counts, key=lambda v: (-counts[v], v))


def detect(ledger, current, *, now, contradictions=(), repo_root="."):
    fl = _load_dependency(repo_root)
    normalize = _get(fl, "normalize")
    claim_key = _get(fl, "claim_key")

    runs = list(_get(ledger, "runs"))
    observations = list(_get(ledger, "observations"))
    events = list(_get(ledger, "events"))
    run_by_id = {_get(r, "run_id"): r for r in runs}

    # Active and previous runs per source.
    active_by_source = {}
    active_ids = set()
    prev_src = {}
    prev_by_source = {}
    for src, chash in current.items():
        hashed = [r for r in runs if _get(r, "source_id") == src and _get(r, "content_hash") == chash]
        if not hashed:
            continue
        top = _latest(hashed)
        act = [r for r in hashed if _mp(r) == _mp(top)]
        active_by_source[src] = act
        active_ids.update(_get(r, "run_id") for r in act)
        others = [r for r in runs if _get(r, "source_id") == src and _get(r, "content_hash") != chash]
        if others:
            prev = _latest(others)
            prev_runs = [
                r for r in others
                if _get(r, "content_hash") == _get(prev, "content_hash") and _mp(r) == _mp(prev)
            ]
            prev_by_source[src] = prev_runs
            for r in prev_runs:
                prev_src[_get(r, "run_id")] = src

    def fact_of(o):
        return _get(o, "fact")

    def key_of(o):
        return _get(o, "claim_key")

    def src_of(o):
        return _get(run_by_id[_get(o, "run_id")], "source_id")

    def started_of(o):
        return _get(run_by_id[_get(o, "run_id")], "started_at")

    def quote_of(o):
        return _get(_get(fact_of(o), "evidence"), "quote")

    def confidence_of(o):
        return _get(_get(fact_of(o), "evidence"), "confidence")

    def value_of(o):
        f = fact_of(o)
        if _get(f, "kind") == "attribute":
            v = _get(f, "value")
            if isinstance(v, bool):
                v = "true" if v else "false"
            return normalize(str(v))
        return "true"

    def subj_key(o):
        k = _get(o, "entity_key")
        if k is not None:
            return k
        f = fact_of(o)
        return claim_key({"kind": "entity", "entity_type": _get(f, "entity_type"),
                          "entity_name": _get(f, "entity_name")})

    def target_key(o):
        k = _get(o, "target_key")
        if k is not None:
            return k
        f = fact_of(o)
        return claim_key({"kind": "entity", "entity_type": _get(f, "target_type"),
                          "entity_name": _get(f, "target_name")})

    def refs(o):
        kind = _get(fact_of(o), "kind")
        if kind == "attribute":
            return [subj_key(o)]
        if kind == "relationship":
            return [subj_key(o), target_key(o)]
        return []

    by_key = {}
    for o in observations:
        by_key.setdefault(key_of(o), []).append(o)

    active = [o for o in observations if _get(o, "run_id") in active_ids]
    act_obs = {}
    for o in active:
        act_obs.setdefault(key_of(o), []).append(o)

    # Dropped claim keys and their previous observations.
    dropped_keys = {}
    for src, prs in prev_by_source.items():
        sets = [{key_of(o) for o in observations if _get(o, "run_id") == _get(r, "run_id")} for r in prs]
        dropped_keys[src] = set.intersection(*sets) - set(act_obs)
    prev_obs = {}
    for o in observations:
        rid = _get(o, "run_id")
        if rid in prev_src and key_of(o) in dropped_keys[prev_src[rid]]:
            prev_obs.setdefault(key_of(o), []).append(o)

    # Audit state.
    last = {}
    resolved_val = {}
    opened_at_ev = {}
    for e in events:
        did = _get(e, "discrepancy_id")
        last[did] = e
        action = _get(e, "action")
        if action == "resolved":
            resolved_val[did] = _get(e, "value")
        if action in ("opened", "reopened"):
            opened_at_ev[did] = _get(e, "at")

    def state(did, kind, fp):
        e = last.get(did)
        if e is None:
            if kind == "superseded":
                return "accepted", "accepted"
            return "open", "opened"
        action = _get(e, "action")
        if action == "closed":
            return "open", "reopened"
        if action in ("resolved", "accepted"):
            efp = _get(e, "fingerprint")
            if efp is not None and efp != fp:
                return "open", "reopened"
            return action, None
        return "open", None

    def make_claim(k, first, support, nruns, cur):
        f = fact_of(first)
        kind = _get(f, "kind")
        field = {"attribute": "attribute", "relationship": "relation"}.get(kind)
        subject = _get(f, field) if field else None
        seen = [started_of(o) for o in by_key[k]]
        return Claim(k, kind, _get(f, "entity_type"), _get(f, "entity_name"), subject,
                     _get(f, "target_name"), cur, support, nruns, min(seen), max(seen))

    claims = []
    subj = {}
    for k, a_obs in act_obs.items():
        sources = {src_of(o) for o in a_obs}
        nruns = sum(len(active_by_source[s]) for s in sources)
        support = len({_get(o, "run_id") for o in a_obs})
        claims.append(make_claim(k, a_obs[0], support, nruns, _majority([value_of(o) for o in a_obs])))
        subj[k] = subj_key(a_obs[0])
    dropped_claims = []
    for k, p_obs in prev_obs.items():
        nruns = len(active_by_source[src_of(p_obs[0])])
        c = make_claim(k, p_obs[0], 0, nruns, _majority([value_of(o) for o in p_obs]))
        dropped_claims.append(c)
        subj[k] = subj_key(p_obs[0])

    claim_keys = set(act_obs) | set(prev_obs)
    cv = {}
    for o in observations:
        if key_of(o) in claim_keys:
            cv.setdefault((key_of(o), value_of(o)), []).append(o)
    values = [
        ClaimValue(k, v, len(os_), min(started_of(o) for o in os_), max(started_of(o) for o in os_))
        for (k, v), os_ in cv.items()
    ]

    unstable_ent = {c.claim_key for c in claims if c.kind == "entity" and c.support < c.runs}
    dropped_ent = {c.claim_key for c in dropped_claims if c.kind == "entity"}

    drafts = []

    def draft(kind, did_key, k, vals, os_, check):
        drafts.append((discrepancy_id(kind, did_key), kind, k, vals,
                       [_get(o, "observation_id") for o in os_],
                       sorted({src_of(o) for o in os_}), check))

    for c in claims:
        k = c.claim_key
        a_obs = act_obs[k]
        vals = sorted({value_of(o) for o in a_obs})
        q = quote_of(a_obs[0])
        s = src_of(a_obs[0])
        unstable = c.support < c.runs
        echo = any(r in unstable_ent for r in refs(a_obs[0]))
        if unstable and not echo:
            draft("unstable", k, k, vals, a_obs,
                  f'Seen in {c.support} of {c.runs} passes. Re-read "{q}" in {s} and confirm or reject: '
                  f'{c.entity_type} "{c.entity_name}".')
        if c.kind == "attribute" and len(vals) >= 2:
            did = discrepancy_id("value_conflict", k)
            if state(did, "value_conflict", "|".join(vals))[0] == "resolved":
                c.current_value = resolved_val[did]
            draft("value_conflict", k, k, vals, a_obs,
                  f'Values differ: {" / ".join(vals)}. Check the quoted evidence and resolve to one value.')
        if c.kind == "relationship" and c.subject == "supersedes":
            draft("superseded", k, k, vals, a_obs,
                  f'"{c.entity_name}" replaces "{c.target_name}". Confirm the earlier decision no longer holds.')
        if not unstable and len(a_obs) == 1 and confidence_of(a_obs[0]) < 0.7:
            draft("low_support", k, k, vals, a_obs,
                  f'One weak sighting (confidence {confidence_of(a_obs[0])}). Confirm "{q}" in {s}.')

    for c in dropped_claims:
        k = c.claim_key
        p_obs = prev_obs[k]
        if any(r in dropped_ent for r in refs(p_obs[0])):
            continue
        vals = sorted({value_of(o) for o in p_obs})
        draft("dropped", k, k, vals, p_obs,
              f"Seen in every pass of the previous version of {src_of(p_obs[0])} but in none of the current one. "
              f'Check whether "{quote_of(p_obs[0])}" was removed or missed.')

    claims = claims + dropped_claims
    index = {c.claim_key: i for i, c in enumerate(claims)}

    def label(c):
        text = f'{c.entity_type} "{c.entity_name}"'
        if c.kind == "attribute":
            text += f": {c.subject} = {c.current_value}"
        if c.kind == "relationship":
            text += f' {c.subject} "{c.target_name}"'
        return text

    seen_pairs = set()
    groups = {}
    for i, pair in enumerate(contradictions):
        a, b = pair
        unordered = frozenset((a, b))
        if unordered in seen_pairs:
            continue
        seen_pairs.add(unordered)
        if a not in index or b not in index or a == b:
            continue
        if any(subj_key(o) == subj[b] for o in act_obs.get(a, [])) or \
                any(subj_key(o) == subj[a] for o in act_obs.get(b, [])):
            continue
        group = frozenset((subj[a], subj[b]))
        n = (claims[index[a]].kind == "attribute") + (claims[index[b]].kind == "attribute")
        if group not in groups or n > groups[group][0]:
            groups[group] = (n, i, a, b)
    for _n, _i, a, b in sorted(groups.values(), key=lambda t: t[1]):
        first, second = sorted((a, b), key=index.get)
        c1, c2 = claims[index[first]], claims[index[second]]
        l1, l2 = label(c1), label(c2)
        os_ = [o for o in active if key_of(o) in (first, second)]
        draft("contradiction", first + "||" + second, first, sorted([l1, l2]), os_,
              f"These claims disagree: {l1} / {l2}. Check which one holds now.")

    def event(did, action, fp, note):
        return {"event_id": _event_id(did, action, now), "at": now, "discrepancy_id": did,
                "action": action, "actor": "rule:detector", "note": note, "value": None,
                "fingerprint": fp}

    new_events = []
    discrepancies = []
    detected = set()
    for did, kind, k, vals, oids, srcs, check in drafts:
        fp = "|".join(vals)
        status, action = state(did, kind, fp)
        opened_at = opened_at_ev.get(did)
        if action is not None:
            new_events.append(event(did, action, fp, None))
        if action in ("opened", "reopened"):
            opened_at = now
        detected.add(did)
        discrepancies.append(Discrepancy(did, kind, k, status, vals, oids, srcs, check, opened_at))

    for did, e in last.items():
        if _get(e, "action") in ("opened", "reopened") and did not in detected:
            new_events.append(event(did, "closed", None, "no longer observed"))

    return Detection(claims, values, discrepancies, new_events)
