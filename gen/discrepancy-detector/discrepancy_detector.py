"""Discrepancy detector: finds where the facts in the ledger disagree."""

import dataclasses
import datetime
import hashlib
import importlib.util
import os
import re
import sys

MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11,
    "december": 12,
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8,
    "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}

KINDS = ("unstable", "value_conflict", "superseded", "low_support", "dropped", "contradiction", "cross_source")

_MULTIPLIERS = {"k", "m", "mm", "b", "bn", "mn"}

_RE_YMD = re.compile(r"([0-9]{4})([-/])([0-9]{1,2})\2([0-9]{1,2})")
_RE_YM = re.compile(r"([0-9]{4})-([0-9]{1,2})")
_RE_MDY = re.compile(r"([a-z]+)\.? ([0-9]{1,2})(?:st|nd|rd|th)?,? ([0-9]{4})")
_RE_DMY = re.compile(r"([0-9]{1,2})(?:st|nd|rd|th)? ([a-z]+)\.?,? ([0-9]{4})")
_RE_MY = re.compile(r"([a-z]+)\.?,? ([0-9]{4})")
_RE_NUM = re.compile(r"(-?[0-9]+(?:\.[0-9]+)?) ?([^\W\d_]+|%)")


@dataclasses.dataclass(eq=True)
class Detection:
    claims: list
    values: list
    discrepancies: list
    new_events: list


@dataclasses.dataclass(eq=True)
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


@dataclasses.dataclass(eq=True)
class ClaimValue:
    claim_key: str
    value: str
    observations: int
    first_seen: str
    last_seen: str


@dataclasses.dataclass(eq=True)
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


def _g(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def discrepancy_id(kind, claim_key):
    return _sha16(kind + "|" + claim_key)


def _valid(year, month, day):
    try:
        datetime.date(int(year), int(month), int(day))
    except ValueError:
        return False
    return True


def canonical(text):
    m = _RE_YMD.fullmatch(text)
    if m and _valid(m[1], m[3], m[4]):
        return f"{m[1]}-{int(m[3]):02d}-{int(m[4]):02d}"
    m = _RE_YM.fullmatch(text)
    if m and _valid(m[1], m[2], 1):
        return f"{m[1]}-{int(m[2]):02d}"
    m = _RE_MDY.fullmatch(text)
    if m and m[1] in MONTHS and _valid(m[3], MONTHS[m[1]], m[2]):
        return f"{m[3]}-{MONTHS[m[1]]:02d}-{int(m[2]):02d}"
    m = _RE_DMY.fullmatch(text)
    if m and m[2] in MONTHS and _valid(m[3], MONTHS[m[2]], m[1]):
        return f"{m[3]}-{MONTHS[m[2]]:02d}-{int(m[1]):02d}"
    m = _RE_MY.fullmatch(text)
    if m and m[1] in MONTHS:
        return f"{m[2]}-{MONTHS[m[1]]:02d}"
    m = _RE_NUM.fullmatch(text)
    if m and m[2] not in _MULTIPLIERS:
        return f"{m[1]} {m[2]}"
    return text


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


def _subject(fact):
    if fact["kind"] == "attribute":
        return fact["attribute"]
    if fact["kind"] == "relationship":
        return fact["relation"]
    return None


def _most(vals):
    counts = {}
    for v in vals:
        counts[v] = counts.get(v, 0) + 1
    return min(counts, key=lambda v: (-counts[v], v))


def detect(ledger, current, *, now, contradictions=(), cross_source=(), repo_root="."):
    fl = _load_fact_ledger(repo_root)
    normalize = fl.normalize
    claim_key = fl.claim_key

    runs = list(_g(ledger, "runs"))
    obs = list(_g(ledger, "observations"))
    events = list(_g(ledger, "events"))

    run_by_id = {_g(r, "run_id"): r for r in runs}

    def mp(r):
        return (_g(r, "model"), _g(r, "prompt_version"))

    def latest(rs):
        best = rs[0]
        for r in rs[1:]:
            if _g(r, "started_at") >= _g(best, "started_at"):
                best = r
        return best

    # Active runs.
    active_by_source = {}
    for source, h in current.items():
        cands = [r for r in runs if _g(r, "source_id") == source and _g(r, "content_hash") == h]
        if cands:
            top = mp(latest(cands))
            cands = [r for r in cands if mp(r) == top]
        active_by_source[source] = [_g(r, "run_id") for r in cands]
    active_runs = {rid for ids in active_by_source.values() for rid in ids}

    def fact(i):
        return _g(obs[i], "fact")

    def ckey(i):
        return _g(obs[i], "claim_key")

    def rid_of(i):
        return _g(obs[i], "run_id")

    def source(i):
        return _g(run_by_id[rid_of(i)], "source_id")

    def started(i):
        return _g(run_by_id[rid_of(i)], "started_at")

    def oid(i):
        return _g(obs[i], "observation_id")

    def entity_ck(t, n):
        return claim_key({"kind": "entity", "entity_type": t, "entity_name": n})

    def subj(i):
        f = fact(i)
        return _g(obs[i], "entity_key") or entity_ck(f["entity_type"], f["entity_name"])

    def target(i):
        f = fact(i)
        return _g(obs[i], "target_key") or entity_ck(f["target_type"], f["target_name"])

    def value(i):
        f = fact(i)
        if f["kind"] == "attribute":
            return canonical(normalize(str(f.get("value"))))
        return "true"

    def start(i):
        loc = fact(i)["evidence"].get("location")
        s = None if loc is None else loc.get("start")
        return -1 if s is None else s

    all_by_key = {}
    act_by_key = {}
    for i in range(len(obs)):
        k = ckey(i)
        all_by_key.setdefault(k, []).append(i)
        if rid_of(i) in active_runs:
            act_by_key.setdefault(k, []).append(i)

    # Retired entities.
    retired = set()
    for k, idx in act_by_key.items():
        f = fact(idx[0])
        if f["kind"] == "relationship" and f["relation"] == "supersedes":
            retired.update(target(i) for i in idx)

    def per_run(idx):
        best = {}
        for i in idx:
            r = rid_of(i)
            if r not in best or start(i) >= start(best[r]):
                best[r] = i
        return [value(i) for i in best.values()]

    info = {}
    for k, idx in act_by_key.items():
        f = fact(idx[0])
        srcs = {source(i) for i in idx}
        info[k] = {
            "fact": f,
            "kind": f["kind"],
            "subj": subj(idx[0]),
            "target": target(idx[0]) if f["kind"] == "relationship" else None,
            "act": idx,
            "support": len({rid_of(i) for i in idx}),
            "runs": sum(len(active_by_source[s]) for s in srcs),
            "standing": per_run([i for i in idx if subj(i) not in retired]) or per_run(idx),
        }

    unstable = {k for k, c in info.items() if c["runs"] >= 2 and 0 < c["support"] < c["runs"]}

    # Dropped claims.
    prev_runs = {}
    dropped_keys = {}
    for source_id, h in current.items():
        others = [r for r in runs if _g(r, "source_id") == source_id and _g(r, "content_hash") != h]
        if not active_by_source[source_id] or not others:
            continue
        p = latest(others)
        prev = [r for r in others if _g(r, "content_hash") == _g(p, "content_hash") and mp(r) == mp(p)]
        ids = {_g(r, "run_id") for r in prev}
        seen = {r: set() for r in ids}
        for i in range(len(obs)):
            if rid_of(i) in ids:
                seen[rid_of(i)].add(ckey(i))
        prev_runs[source_id] = ids
        dropped_keys[source_id] = set.intersection(*seen.values()) - set(act_by_key)

    dropped = {}
    for i in range(len(obs)):
        for s, ids in prev_runs.items():
            if rid_of(i) in ids and ckey(i) in dropped_keys[s]:
                dropped.setdefault(ckey(i), []).append(i)

    for k, idx in dropped.items():
        f = fact(idx[0])
        info[k] = {
            "fact": f,
            "kind": f["kind"],
            "subj": subj(idx[0]),
            "target": target(idx[0]) if f["kind"] == "relationship" else None,
            "act": [],
            "support": 0,
            "runs": len(active_by_source[source(idx[0])]),
        }

    claim_index = {k: n for n, k in enumerate(info)}

    # Status helpers.
    last = {}
    opened_at = {}
    for e in events:
        did = _g(e, "discrepancy_id")
        last[did] = e
        if _g(e, "action") in ("opened", "reopened"):
            opened_at[did] = _g(e, "at")

    def status(kind, did, fp):
        e = last.get(did)
        if e is None:
            return ("accepted", "accepted") if kind == "superseded" else ("open", "opened")
        action = _g(e, "action")
        if action == "closed":
            return "open", "reopened"
        if action in ("resolved", "accepted"):
            efp = _g(e, "fingerprint")
            if efp is not None and efp != fp:
                return "open", "reopened"
            return action, None
        return "open", None

    pending = []

    def add(kind, ck, did, values, idx, check):
        pending.append((kind, ck, did, values, [oid(i) for i in sorted(idx)],
                        sorted({source(i) for i in idx}), check))

    vc_fp = {}
    for k in act_by_key:
        c = info[k]
        f = c["fact"]
        idx = c["act"]
        vals = sorted({value(i) for i in idx})
        q = f["evidence"]["quote"]
        s = source(idx[0])
        st = sorted(set(c["standing"]))
        if k in unstable and not (c["kind"] != "entity" and (c["subj"] in unstable or c["target"] in unstable)):
            add("unstable", k, discrepancy_id("unstable", k), vals, idx,
                f'Seen in {c["support"]} of {c["runs"]} passes. Re-read "{q}" in {s} and confirm or reject: '
                f'{f["entity_type"]} "{f["entity_name"]}".')
        if c["kind"] == "attribute" and len(st) >= 2:
            vc_fp[k] = "|".join(vals)
            add("value_conflict", k, discrepancy_id("value_conflict", k), vals, idx,
                f'Values differ: {" / ".join(vals)}. Check the quoted evidence and resolve to one value.')
        if c["kind"] == "relationship" and f["relation"] == "supersedes":
            add("superseded", k, discrepancy_id("superseded", k), vals, idx,
                f'"{f["entity_name"]}" replaces "{f["target_name"]}". Confirm the earlier decision no longer holds.')
        elif c["kind"] == "attribute" and len(vals) >= 2 and len(st) == 1:
            others = [v for v in vals if v != st[0]]
            add("superseded", k, discrepancy_id("superseded", k), vals, idx,
                f'{f["attribute"]} changed to {st[0]}; earlier {" / ".join(others)}. '
                f'Confirm the earlier value no longer holds.')
        if k not in unstable and len(idx) == 1 and f["evidence"]["confidence"] < 0.7:
            add("low_support", k, discrepancy_id("low_support", k), vals, idx,
                f'One weak sighting (confidence {str(f["evidence"]["confidence"])}). Confirm "{q}" in {s}.')

    for k, idx in dropped.items():
        c = info[k]
        if c["kind"] != "entity" and (c["subj"] in dropped or c["target"] in dropped):
            continue
        vals = sorted({value(i) for i in idx})
        q = fact(idx[0])["evidence"]["quote"]
        s = source(idx[0])
        add("dropped", k, discrepancy_id("dropped", k), vals, idx,
            f'Seen in every pass of the previous version of {s} but in none of the current one. '
            f'Check whether "{q}" was removed or missed.')

    # Claims with current values.
    claim_obj = {}
    for k, c in info.items():
        f = c["fact"]
        if k in dropped:
            cv = _most([value(i) for i in dropped[k]])
        elif k in vc_fp and status("value_conflict", discrepancy_id("value_conflict", k), vc_fp[k])[0] == "resolved":
            cv = _g(last[discrepancy_id("value_conflict", k)], "value")
        else:
            cv = _most(c["standing"])
        times = [started(i) for i in all_by_key[k]]
        claim_obj[k] = Claim(k, f["kind"], f["entity_type"], f["entity_name"], _subject(f),
                             f.get("target_name"), cv, c["support"], c["runs"], min(times), max(times))
    claims = list(claim_obj.values())

    def label(k):
        cl = claim_obj[k]
        text = f'{cl.entity_type} "{cl.entity_name}"'
        if cl.kind == "attribute":
            text += f": {cl.subject} = {cl.current_value}"
        elif cl.kind == "relationship":
            text += f' {cl.subject} "{cl.target_name}"'
        return text

    # Contradictions.
    seen_pairs = set()
    groups = {}
    for pos, pair in enumerate(contradictions):
        a, b = pair
        if a not in info or b not in info or a == b:
            continue
        u = frozenset((a, b))
        if u in seen_pairs:
            continue
        seen_pairs.add(u)
        sa, sb = info[a]["subj"], info[b]["subj"]
        if any(subj(i) == sb for i in info[a]["act"]) or any(subj(i) == sa for i in info[b]["act"]):
            continue
        if sa in retired or sb in retired:
            continue
        g = tuple(sorted((sa, sb)))
        n = sum(1 for x in (a, b) if info[x]["kind"] == "attribute")
        if g not in groups or n > groups[g][1]:
            groups[g] = (pos, n, a, b)
    for _pos, _n, a, b in sorted(groups.values(), key=lambda t: t[0]):
        first, second = sorted((a, b), key=lambda x: claim_index[x])
        idx = info[first]["act"] + info[second]["act"]
        add("contradiction", first, discrepancy_id("contradiction", first + "||" + second),
            sorted([label(first), label(second)]), idx,
            f"These claims disagree: {label(first)} / {label(second)}. Check which one holds now.")

    # Cross-source findings.
    covered = set()
    for fd in cross_source:
        k = fd["claim_key"]
        if k in info and info[k]["kind"] == "attribute":
            covered.add((info[k]["subj"], fd["source_id"], fd["entity"], fd["row"]))
    given = set()
    for fd in cross_source:
        k = fd["claim_key"]
        if k not in info:
            continue
        if info[k]["kind"] == "entity" and (info[k]["subj"], fd["source_id"], fd["entity"], fd["row"]) in covered:
            continue
        did = discrepancy_id("cross_source", k + "||" + fd["source_id"] + "#" + fd["entity"] + ":" + str(fd["row"]))
        if did in given:
            continue
        given.add(did)
        idx = info[k]["act"]
        lab = label(k)
        pending.append((
            "cross_source", k, did,
            sorted([lab, f'{fd["entity"]} row {fd["row"]}: {fd["column"]} = {fd["value"]}']),
            [oid(i) for i in sorted(idx)],
            sorted({source(i) for i in idx} | {fd["source_id"]}),
            f'The conversations say {lab}; {fd["source_id"]} row {fd["row"]} has {fd["column"]} = "{fd["value"]}". '
            f'Check which is right and correct the other.',
        ))

    # Claim values.
    cv_map = {}
    for i in range(len(obs)):
        k = ckey(i)
        if k in info:
            cv_map.setdefault((k, value(i)), []).append(i)
    values = []
    for (k, v), idx in cv_map.items():
        times = [started(i) for i in idx]
        values.append(ClaimValue(k, v, len(idx), min(times), max(times)))

    # Status and audit events.
    def make_event(did, action, fp, note=None):
        return {
            "event_id": _sha16(did + "|" + action + "|" + now),
            "at": now,
            "discrepancy_id": did,
            "action": action,
            "actor": "rule:detector",
            "note": note,
            "value": None,
            "fingerprint": fp,
        }

    new_events = []
    discrepancies = []
    detected = set()
    for kind, ck, did, vals, oids, sids, check in pending:
        fp = "|".join(vals)
        st, action = status(kind, did, fp)
        if action is not None:
            new_events.append(make_event(did, action, fp))
            if action in ("opened", "reopened"):
                opened_at[did] = now
        detected.add(did)
        discrepancies.append(Discrepancy(did, kind, ck, st, vals, oids, sids, check, opened_at.get(did)))

    for did, e in last.items():
        if _g(e, "action") in ("opened", "reopened") and did not in detected:
            new_events.append(make_event(did, "closed", None, "no longer observed"))

    return Detection(claims, values, discrepancies, new_events)
