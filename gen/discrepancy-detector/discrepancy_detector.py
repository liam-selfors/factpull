"""Discrepancy Detector: finds where the facts in a fact ledger disagree."""

import hashlib
import importlib.util
import os
import sys
from dataclasses import dataclass

KINDS = ("unstable", "value_conflict", "superseded", "low_support", "dropped", "contradiction", "cross_source")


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
        return obj[name]
    return getattr(obj, name)


def _opt(obj, name):
    if isinstance(obj, dict):
        return obj.get(name)
    return getattr(obj, name, None)


def _h(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def discrepancy_id(kind, claim_key):
    return _h(kind + "|" + claim_key)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load_fact_ledger(repo_root):
    d = os.path.join(repo_root, "gen", "fact-ledger")
    if not os.path.isdir(d):
        d = os.path.join(_tool_root(), "gen", "fact-ledger")
    path = os.path.realpath(os.path.join(d, "fact_ledger.py"))
    mod = sys.modules.get("fact_ledger")
    if mod is not None and getattr(mod, "__file__", None) and os.path.realpath(mod.__file__) == path:
        return mod
    spec = importlib.util.spec_from_file_location("fact_ledger", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["fact_ledger"] = mod
    spec.loader.exec_module(mod)
    return mod


def detect(ledger, current, *, now, contradictions=(), cross_source=(), repo_root="."):
    fl = _load_fact_ledger(repo_root)
    runs = list(_get(ledger, "runs"))
    observations = list(_get(ledger, "observations"))
    events = list(_get(ledger, "events"))
    run_by_id = {_get(r, "run_id"): r for r in runs}

    def latest(indexed):
        return max(indexed, key=lambda ir: (_get(ir[1], "started_at"), ir[0]))[1]

    def mp(r):
        return (_get(r, "model"), _get(r, "prompt_version"))

    # Active and previous runs per source.
    active_runs = {}
    previous_runs = {}
    for source, h in current.items():
        own = [(i, r) for i, r in enumerate(runs) if _get(r, "source_id") == source]
        hashed = [ir for ir in own if _get(ir[1], "content_hash") == h]
        if not hashed:
            continue
        top = mp(latest(hashed))
        active_runs[source] = {_get(r, "run_id") for _, r in hashed if mp(r) == top}
        older = [ir for ir in own if _get(ir[1], "content_hash") != h]
        if older:
            p = latest(older)
            previous_runs[source] = {
                _get(r, "run_id") for _, r in older
                if _get(r, "content_hash") == _get(p, "content_hash") and mp(r) == mp(p)
            }
    active_ids = set()
    for ids in active_runs.values():
        active_ids |= ids

    def run_of(o):
        return run_by_id[_get(o, "run_id")]

    def src(o):
        return _get(run_of(o), "source_id")

    def started(o):
        return _get(run_of(o), "started_at")

    def fact(o):
        return _get(o, "fact")

    def evidence(o):
        return _get(fact(o), "evidence")

    def value_of(o):
        f = fact(o)
        if _get(f, "kind") == "attribute":
            return fl.normalize(str(_get(f, "value")))
        return "true"

    def entity_ck(etype, ename):
        return fl.claim_key({"kind": "entity", "entity_type": etype, "entity_name": ename})

    def subj_key(o):
        k = _opt(o, "entity_key")
        if k is None:
            f = fact(o)
            k = entity_ck(_get(f, "entity_type"), _get(f, "entity_name"))
        return k

    def target_key(o):
        k = _opt(o, "target_key")
        if k is None:
            f = fact(o)
            k = entity_ck(_get(f, "target_type"), _get(f, "target_name"))
        return k

    def majority(obs):
        counts = {}
        for o in obs:
            v = value_of(o)
            counts[v] = counts.get(v, 0) + 1
        return min(counts, key=lambda v: (-counts[v], v))

    # Audit state.
    last = {}
    opened_at = {}
    for e in events:
        d = _get(e, "discrepancy_id")
        last[d] = e
        if _get(e, "action") in ("opened", "reopened"):
            opened_at[d] = _get(e, "at")

    def state(did, fp):
        e = last[did]
        a = _get(e, "action")
        if a == "closed":
            return "open", "reopened"
        if a in ("resolved", "accepted"):
            efp = _get(e, "fingerprint")
            if efp is not None and efp != fp:
                return "open", "reopened"
            return a, None
        return "open", None

    active_obs = [o for o in observations if _get(o, "run_id") in active_ids]
    all_by_key = {}
    for o in observations:
        all_by_key.setdefault(_get(o, "claim_key"), []).append(o)
    active_by_key = {}
    for o in active_obs:
        active_by_key.setdefault(_get(o, "claim_key"), []).append(o)

    # Dropped claims.
    drop_runs = {}
    for source, prs in previous_runs.items():
        sets = [
            {_get(o, "claim_key") for o in observations if _get(o, "run_id") == rid}
            for rid in prs
        ]
        for k in set.intersection(*sets) - set(active_by_key):
            drop_runs.setdefault(k, set()).update(prs)
    prev_by_key = {}
    for o in observations:
        k = _get(o, "claim_key")
        if _get(o, "run_id") in drop_runs.get(k, ()):
            prev_by_key.setdefault(k, []).append(o)

    def make_claim(key, first, current_value, support, nruns):
        f = fact(first)
        kind = _get(f, "kind")
        subject = None
        if kind == "attribute":
            subject = _get(f, "attribute")
        elif kind == "relationship":
            subject = _get(f, "relation")
        times = [started(o) for o in all_by_key[key]]
        return Claim(key, kind, _get(f, "entity_type"), _get(f, "entity_name"), subject,
                     _opt(f, "target_name"), current_value, support, nruns, min(times), max(times))

    claims = []
    info = {}
    unstable_keys = set()
    for key, obs in active_by_key.items():
        first = obs[0]
        sources = {src(o) for o in obs}
        group = set()
        for s in sources:
            group |= active_runs[s]
        support = len({_get(o, "run_id") for o in obs})
        values = sorted({value_of(o) for o in obs})
        cv = majority(obs)
        if _get(fact(first), "kind") == "attribute" and len(values) >= 2:
            did = discrepancy_id("value_conflict", key)
            if did in last and state(did, "|".join(values))[0] == "resolved":
                cv = _get(last[did], "value")
        claim = make_claim(key, first, cv, support, len(group))
        if len(group) >= 2 and 0 < support < len(group):
            unstable_keys.add(key)
        claims.append(claim)
        info[key] = {"active": obs, "first": first, "values": values, "sources": sorted(sources)}
    for key, obs in prev_by_key.items():
        first = obs[0]
        claim = make_claim(key, first, majority(obs), 0, len(active_runs[src(first)]))
        claims.append(claim)
        info[key] = {"active": [], "first": first, "prev": obs}
    claims_by_key = {c.claim_key: c for c in claims}
    claim_pos = {c.claim_key: i for i, c in enumerate(claims)}
    for key, i in info.items():
        i["subj"] = subj_key(i["first"])
        if claims_by_key[key].kind == "relationship":
            i["target"] = target_key(i["first"])

    def echoes(key, keys):
        c = claims_by_key[key]
        if c.kind == "entity":
            return False
        ks = [info[key]["subj"]]
        if c.kind == "relationship":
            ks.append(info[key]["target"])
        return any(k in keys for k in ks)

    def label(c):
        text = '%s "%s"' % (c.entity_type, c.entity_name)
        if c.kind == "attribute":
            text += ": %s = %s" % (c.subject, c.current_value)
        elif c.kind == "relationship":
            text += ' %s "%s"' % (c.subject, c.target_name)
        return text

    found = []
    for c in claims:
        key = c.claim_key
        i = info[key]
        if key in prev_by_key:
            continue
        obs = i["active"]
        first = obs[0]
        q = _get(evidence(first), "quote")
        s = src(first)
        oids = [_get(o, "observation_id") for o in obs]
        vals = i["values"]
        sids = i["sources"]
        cond = key in unstable_keys
        if cond and not echoes(key, unstable_keys):
            found.append(("unstable", key, discrepancy_id("unstable", key), vals, oids, sids,
                          'Seen in %d of %d passes. Re-read "%s" in %s and confirm or reject: %s "%s".'
                          % (c.support, c.runs, q, s, c.entity_type, c.entity_name)))
        if c.kind == "attribute" and len(vals) >= 2:
            found.append(("value_conflict", key, discrepancy_id("value_conflict", key), vals, oids, sids,
                          "Values differ: %s. Check the quoted evidence and resolve to one value."
                          % " / ".join(vals)))
        if c.kind == "relationship" and c.subject == "supersedes":
            found.append(("superseded", key, discrepancy_id("superseded", key), vals, oids, sids,
                          '"%s" replaces "%s". Confirm the earlier decision no longer holds.'
                          % (c.entity_name, c.target_name)))
        if not cond and len(obs) == 1:
            conf = _get(evidence(first), "confidence")
            if conf < 0.7:
                found.append(("low_support", key, discrepancy_id("low_support", key), vals, oids, sids,
                              'One weak sighting (confidence %s). Confirm "%s" in %s.' % (conf, q, s)))
    dropped_keys = set(prev_by_key)
    for key, obs in prev_by_key.items():
        if echoes(key, dropped_keys):
            continue
        first = obs[0]
        q = _get(evidence(first), "quote")
        s = src(first)
        found.append(("dropped", key, discrepancy_id("dropped", key),
                      sorted({value_of(o) for o in obs}),
                      [_get(o, "observation_id") for o in obs],
                      sorted({src(o) for o in obs}),
                      'Seen in every pass of the previous version of %s but in none of the current one. '
                      'Check whether "%s" was removed or missed.' % (s, q)))

    def merged(a, b):
        return any(subj_key(o) == info[b]["subj"] for o in info[a]["active"])

    kept = {}
    for n, pair in enumerate(contradictions):
        a, b = pair
        if a not in claims_by_key or b not in claims_by_key or a == b:
            continue
        if merged(a, b) or merged(b, a):
            continue
        gk = frozenset((info[a]["subj"], info[b]["subj"]))
        attrs = sum(claims_by_key[x].kind == "attribute" for x in (a, b))
        if gk not in kept or attrs > kept[gk][1]:
            kept[gk] = (n, attrs, a, b)
    for _, _, a, b in sorted(kept.values()):
        first, second = sorted((a, b), key=lambda k: claim_pos[k])
        obs = [o for o in active_obs if _get(o, "claim_key") in (first, second)]
        l1 = label(claims_by_key[first])
        l2 = label(claims_by_key[second])
        found.append(("contradiction", first, discrepancy_id("contradiction", first + "||" + second),
                      sorted([l1, l2]),
                      [_get(o, "observation_id") for o in obs],
                      sorted({src(o) for o in obs}),
                      "These claims disagree: %s / %s. Check which one holds now." % (l1, l2)))

    attr_hits = set()
    for f in cross_source:
        k = _get(f, "claim_key")
        if k in claims_by_key and claims_by_key[k].kind == "attribute":
            attr_hits.add((info[k]["subj"], _get(f, "source_id"), _get(f, "entity"), _get(f, "row")))
    given = set()
    for f in cross_source:
        k = _get(f, "claim_key")
        if k not in claims_by_key:
            continue
        c = claims_by_key[k]
        sid = _get(f, "source_id")
        ent = _get(f, "entity")
        row = _get(f, "row")
        col = _get(f, "column")
        val = _get(f, "value")
        did = discrepancy_id("cross_source", k + "||" + sid + "#" + ent + ":" + str(row))
        if did in given:
            continue
        if c.kind == "entity" and (info[k]["subj"], sid, ent, row) in attr_hits:
            continue
        given.add(did)
        obs = info[k]["active"]
        lab = label(c)
        found.append(("cross_source", k, did,
                      sorted([lab, "%s row %s: %s = %s" % (ent, row, col, val)]),
                      [_get(o, "observation_id") for o in obs],
                      sorted({src(o) for o in obs} | {sid}),
                      'The conversations say %s; %s row %s has %s = "%s". Check which is right and correct the other.'
                      % (lab, sid, row, col, val)))

    new_events = []

    def add_event(did, action, fp, note=None):
        new_events.append({
            "event_id": _h(did + "|" + action + "|" + now),
            "at": now,
            "discrepancy_id": did,
            "action": action,
            "actor": "rule:detector",
            "note": note,
            "value": None,
            "fingerprint": fp,
        })

    discrepancies = []
    detected = set()
    for kind, key, did, vals, oids, sids, check in found:
        fp = "|".join(vals)
        detected.add(did)
        if did in last:
            status, action = state(did, fp)
        elif kind == "superseded":
            status, action = "accepted", "accepted"
        else:
            status, action = "open", "opened"
        oa = opened_at.get(did)
        if action is not None:
            add_event(did, action, fp)
        if action in ("opened", "reopened"):
            oa = now
        discrepancies.append(Discrepancy(did, kind, key, status, vals, oids, sids, check, oa))
    for did, e in last.items():
        if _get(e, "action") in ("opened", "reopened") and did not in detected:
            add_event(did, "closed", None, "no longer observed")

    values = []
    entries = {}
    for o in observations:
        k = _get(o, "claim_key")
        if k not in claims_by_key:
            continue
        v = value_of(o)
        t = started(o)
        cv = entries.get((k, v))
        if cv is None:
            cv = ClaimValue(k, v, 0, t, t)
            entries[(k, v)] = cv
            values.append(cv)
        cv.observations += 1
        cv.first_seen = min(cv.first_seen, t)
        cv.last_seen = max(cv.last_seen, t)

    return Detection(claims, values, discrepancies, new_events)
