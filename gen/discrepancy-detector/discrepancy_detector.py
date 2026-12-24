"""Discrepancy detector: finds where the facts recorded in the ledger disagree."""

import datetime
import functools
import hashlib
import importlib.util
import os
import re
import sys
from collections import Counter
from dataclasses import dataclass
from types import SimpleNamespace

KINDS = ("unstable", "value_conflict", "superseded", "low_support", "dropped", "contradiction", "cross_source")

MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8,
    "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}

_FMT = "%Y-%m-%dT%H:%M:%SZ"
_EARLIEST = "1990-01-01T00:00:00Z"
_PREC = {"time": 16, "day": 10, "month": 7, "year": 4}
_PAST = (("used", "to"), ("previously",), ("originally",), ("formerly",), ("no", "longer"), ("instead", "of"))
_GAP_STOP = ("now", "to", "is")
_MULTIPLIERS = ("k", "m", "mm", "b", "bn", "mn")
_MW = r"([^\W\d_]+)\.?"
_DAY = r"(\d{1,2})(?:st|nd|rd|th)?"
_YR = r"(\d{4})"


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


def _g(obj, name):
    if isinstance(obj, dict):
        return obj.get(name)
    return getattr(obj, name, None)


def _tool_root():
    p = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(p) != "gen" and os.path.dirname(p) != p:
        p = os.path.dirname(p)
    return os.path.dirname(p)


def _load(repo_root, slug):
    name = slug.replace("-", "_")
    d = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(d):
        d = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(d, name + ".py"))
    mod = sys.modules.get(name)
    if mod is not None and os.path.realpath(getattr(mod, "__file__", None) or "") == path:
        return mod
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _h16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def discrepancy_id(kind, claim_key):
    return _h16(kind + "|" + claim_key)


def _ymd(y, m, d):
    try:
        datetime.date(int(y), int(m), int(d))
    except ValueError:
        return None
    return f"{y}-{int(m):02d}-{int(d):02d}"


def canonical(text):
    m = re.fullmatch(r"(\d{4})([-/])(\d{1,2})\2(\d{1,2})", text)
    r = m and _ymd(m[1], m[3], m[4])
    if r:
        return r
    m = re.fullmatch(r"(\d{4})-(\d{1,2})", text)
    r = m and _ymd(m[1], m[2], 1)
    if r:
        return r[:7]
    for pat, yi, mi, di in ((rf"{_MW} {_DAY},? {_YR}", 3, 1, 2), (rf"{_DAY} {_MW},? {_YR}", 3, 2, 1)):
        m = re.fullmatch(pat, text)
        r = m and m[mi] in MONTHS and _ymd(m[yi], MONTHS[m[mi]], m[di])
        if r:
            return r
    m = re.fullmatch(rf"{_MW},? {_YR}", text)
    r = m and m[1] in MONTHS and _ymd(m[2], MONTHS[m[1]], 1)
    if r:
        return r[:7]
    m = re.fullmatch(r"(-?\d+(?:\.\d+)?) ?((?:[^\W\d_]|%)+)", text)
    if m and m[2] not in _MULTIPLIERS:
        return f"{m[1]} {m[2]}"
    return text


def _same(a, b):
    n = min(_PREC[a[1]], _PREC[b[1]])
    return a[0][:n] == b[0][:n]


def _later(a, b):
    return not _same(a, b) and a[0] > b[0]


def _date(t):
    return t[0][:min(_PREC[t[1]], 10)]


def _newest_first(a, b):
    return 0 if _same(a, b) else (-1 if a[0] > b[0] else 1)


def _latest(items, said_of):
    top = max(items, key=lambda i: said_of(i)[0])
    return [i for i in items if _same(said_of(i), said_of(top))]


def _said_of(x):
    return x.said


def _said_last(xs):
    dated = [x for x in xs if x.said]
    pool = _latest(dated, _said_of) if dated else xs
    return max(pool, key=lambda x: (x.start, x.pos))


def _most(tally):
    return min(tally, key=lambda v: (-tally[v], v))


def _tally(svs):
    t = Counter()
    for _s, v, n, _t in svs:
        t[v] += n
    return t


def _word(w):
    return re.sub(r"^[\W_]+|[\W_]+$", "", w).casefold()


def _gap_ok(w):
    return not any(ch.isdigit() for ch in w) and w not in _GAP_STOP


def _occurs(words, s, target):
    return any("".join(words[s:e]).replace(",", "") == target for e in range(s + 1, len(words) + 1))


def _marked_past(quote, value):
    words = [_word(w) for w in quote.split()]
    target = str(value).casefold().replace(" ", "").replace(",", "")
    for i in range(len(words)):
        for p in _PAST:
            if tuple(words[i:i + len(p)]) == p:
                j = i + len(p)
                gap = 0
                while gap < 3 and j + gap < len(words) and _gap_ok(words[j + gap]):
                    gap += 1
                if any(_occurs(words, j + k, target) for k in range(gap + 1)):
                    return True
    return False


def _version(r):
    return (r["content_hash"], r["model"], r["prompt_version"])


def _label(c):
    f = c.fact
    s = f'{f["entity_type"]} "{f["entity_name"]}"'
    if c.kind == "attribute":
        s += f": {f['attribute']} = {c.cur}"
    if c.kind == "relationship":
        s += f' {f["relation"]} "{f["target_name"]}"'
    return s


def _subject(f):
    return {"attribute": f.get("attribute"), "relationship": f.get("relation")}.get(f["kind"])


def detect(ledger, current, *, now, contradictions=(), cross_source=(), judgments=None, said=None, repo_root="."):
    fl = _load(repo_root, "fact-ledger")
    judgments = judgments or {}
    said = said or {}
    runs = _g(ledger, "runs")
    run_by_id = {r["run_id"]: r for r in runs}
    hist = {}
    for e in _g(ledger, "events"):
        hist.setdefault(e["discrepancy_id"], []).append(e)

    latest = {}
    for r in runs:
        if current.get(r["source_id"]) == r["content_hash"]:
            p = latest.get(r["source_id"])
            if p is None or r["started_at"] >= p["started_at"]:
                latest[r["source_id"]] = r
    active_by_source = {}
    for r in runs:
        p = latest.get(r["source_id"])
        if p is not None and _version(r) == _version(p):
            active_by_source.setdefault(r["source_id"], []).append(r["run_id"])
    active_ids = {rid for ids in active_by_source.values() for rid in ids}

    prev_of = {}
    for s in active_by_source:
        others = [r for r in runs if r["source_id"] == s and r["content_hash"] != current[s]]
        top = max(reversed(others), key=lambda r: r["started_at"], default=None)
        prev = frozenset(r["run_id"] for r in others if _version(r) == _version(top))
        for rid in prev:
            prev_of[rid] = prev

    def entity_key(t, n):
        return fl.claim_key({"kind": "entity", "entity_type": t, "entity_name": n})

    limit = (datetime.datetime.strptime(now, _FMT) + datetime.timedelta(days=1)).strftime(_FMT)
    obs = []
    for pos, o in enumerate(_g(ledger, "observations")):
        f = o["fact"]
        run = run_by_id[o["run_id"]]
        ev = f["evidence"]
        kind = f["kind"]
        x = SimpleNamespace(pos=pos, id=o["observation_id"], key=o["claim_key"], fact=f, kind=kind,
                            run=o["run_id"], src=run["source_id"], started=run["started_at"],
                            active=o["run_id"] in active_ids, quote=ev["quote"], conf=ev["confidence"],
                            said=None, impossible=None, speaker=None)
        x.value = canonical(fl.normalize(str(f["value"]))) if kind == "attribute" else "true"
        x.subj = o.get("entity_key") or entity_key(f["entity_type"], f["entity_name"])
        x.tgt = (o.get("target_key") or entity_key(f["target_type"], f["target_name"])) if kind == "relationship" else None
        start = (ev.get("location") or {}).get("start")
        x.start = -1 if start is None else start
        entry = said.get(x.src, {})
        if o.get("message_id") in entry:
            e = entry[o.get("message_id")]
            x.speaker = e[2] if len(e) > 2 and e[2] else None
            x.impossible = e[0] if (e[0] > limit or e[0] < _EARLIEST) else None
            past = kind == "attribute" and _marked_past(x.quote, f["value"])
            x.said = None if x.impossible or past else (e[0], e[1])
        obs.append(x)

    act = [x for x in obs if x.active]
    retired = {x.tgt for x in act if x.kind == "relationship" and x.fact["relation"] == "supersedes"}
    acts_by = {}
    for x in act:
        acts_by.setdefault(x.key, []).append(x)
    all_by = {}
    for x in obs:
        all_by.setdefault(x.key, []).append(x)

    C = {}
    for k, xs in acts_by.items():
        first = xs[0]
        c = SimpleNamespace(key=k, acts=xs, first=first, fact=first.fact, kind=first.kind, subj=first.subj,
                            tgt=first.tgt, dropped=False)
        c.runs = sum(len(active_by_source[s]) for s in {x.src for x in xs})
        c.support = len({x.run for x in xs})
        pool = [x for x in xs if x.subj not in retired] or xs
        per_run = {}
        for x in pool:
            per_run.setdefault(x.run, []).append(x)
        by_src = {}
        for r, ys in per_run.items():
            by_src.setdefault(run_by_id[r]["source_id"], []).append(_said_last(ys).value)
        c.multi = any(len(set(vs)) >= 2 for vs in by_src.values())
        svs = []
        for s in sorted(by_src):
            tally = Counter(by_src[s])
            v = _most(tally)
            ts = [x.said for x in xs if x.src == s and x.value == v and x.said]
            svs.append((s, v, tally[v], max(ts, key=lambda t: t[0], default=None)))
        c.svs = svs
        c.dated = [sv for sv in svs if sv[3]]
        c.top = _latest(c.dated, lambda sv: sv[3]) if c.dated else []
        c.newest = _most(_tally(c.top)) if c.dated else None
        speakers = {x.speaker for x in xs if x.said and x.value == c.newest and x.speaker}
        c.rivals = [x for x in xs if x.said and x.subj not in retired and x.value != c.newest
                    and x.speaker not in speakers] if c.dated else []

        h = hist.get(discrepancy_id("value_conflict", k), [])
        res = [e for e in h if e["action"] == "resolved"]
        c.R = res[-1] if res else None
        c.newer = None
        if c.R is not None:
            at = c.R["at"]
            pre = [x.said for x in all_by[k] if x.said and x.started <= at]
            cand = [x for x in xs if x.started > at and x.said and all(_later(x.said, p) for p in pre)
                    and x.value != c.R["value"]]
            if cand:
                c.newer = max(_latest(cand, _said_of), key=lambda x: x.pos)
        j = judgments.get(k)
        verdict, jval = _g(j, "verdict"), _g(j, "value")
        c.judged = verdict in ("same", "different")
        last = h[-1]["action"] if h else None
        if last == "resolved" or (c.newer is not None and not c.judged):
            c.cur = c.R["value"]
        elif verdict == "same" and jval is not None:
            c.cur = canonical(fl.normalize(jval))
        elif c.newest is not None:
            c.cur = c.newest
        else:
            c.cur = _most(_tally(svs))
        C[k] = c

    seen = {}
    for x in obs:
        if x.run in prev_of:
            seen.setdefault((x.key, prev_of[x.run]), set()).add(x.run)
    dropped = {}
    for x in obs:
        if x.run in prev_of and seen[(x.key, prev_of[x.run])] == prev_of[x.run] and x.key not in acts_by:
            dropped.setdefault(x.key, []).append(x)
    for k, xs in dropped.items():
        first = xs[0]
        C[k] = SimpleNamespace(key=k, acts=[], prev=xs, first=first, fact=first.fact, kind=first.kind,
                               subj=first.subj, tgt=first.tgt, dropped=True, support=0,
                               runs=len(active_by_source[first.src]),
                               cur=_most(Counter(x.value for x in xs)))
    order = {k: i for i, k in enumerate(C)}

    claims = []
    for k, c in C.items():
        f = c.fact
        started = [x.started for x in all_by[k]]
        claims.append(Claim(k, c.kind, f["entity_type"], f["entity_name"], _subject(f), f.get("target_name"),
                            c.cur, c.support, c.runs, min(started), max(started)))

    grouped = {}
    for x in obs:
        if x.key in C:
            grouped.setdefault((x.key, x.value), []).append(x)
    values = [ClaimValue(k, v, len(xs), min(x.started for x in xs), max(x.started for x in xs))
              for (k, v), xs in grouped.items()]

    pending = []

    def add(kind, key, did, vals, xs, extra, check, suffix=""):
        srcs = sorted({x.src for x in xs} | set(extra))
        pending.append((kind, key, did, vals, [x.id for x in xs], srcs, check, "|".join(vals) + suffix))

    unstable_entities = {k for k, c in C.items() if c.kind == "entity" and not c.dropped and c.support < c.runs}
    dropped_entities = {k for k, c in C.items() if c.kind == "entity" and c.dropped}
    for k, c in C.items():
        if c.dropped:
            if c.kind != "entity" and (c.subj in dropped_entities or c.tgt in dropped_entities):
                continue
            vals = sorted({x.value for x in c.prev})
            add("dropped", k, discrepancy_id("dropped", k), vals, c.prev, (),
                f"Seen in every pass of the previous version of {c.first.src} but in none of the current one. "
                f'Check whether "{c.first.quote}" was removed or missed.')
            continue
        xs = c.acts
        f = c.fact
        vals = sorted({x.value for x in xs})
        q, s = c.first.quote, c.first.src
        unstable = c.support < c.runs
        if unstable and not (c.kind != "entity" and (c.subj in unstable_entities or c.tgt in unstable_entities)):
            add("unstable", k, discrepancy_id("unstable", k), vals, xs, (),
                f'Seen in {c.support} of {c.runs} passes. Re-read "{q}" in {s} and confirm or reject: '
                f'{f["entity_type"]} "{f["entity_name"]}".')
        vc = c.kind == "attribute" and not c.judged and (
            c.multi
            or (bool(c.dated) and (len({sv[1] for sv in c.top}) >= 2
                                   or any(sv[3] is None and sv[1] != c.newest for sv in c.svs)
                                   or bool(c.rivals)))
            or (not c.dated and len({sv[1] for sv in c.svs}) >= 2)
            or c.newer is not None)
        if vc:
            if c.newer is not None:
                check = (f"You resolved this to {c.R['value']} on {c.R['at'][:10]}. "
                         f"A newer statement on {_date(c.newer.said)} says {c.newer.value}.")
                suffix = "|after " + c.newer.id
            elif c.rivals:
                cands = [x for x in xs if x.said and x.subj not in retired]
                entries = []
                for v in sorted({x.value for x in cands}):
                    best = min(_latest([x for x in cands if x.value == v], _said_of),
                               key=lambda x: (x.src, -x.start, -x.pos))
                    entries.append((v, best))
                entries.sort(key=functools.cmp_to_key(lambda a, b: _newest_first(a[1].said, b[1].said)))
                listed = " and ".join(f"{v} ({b.src}, {_date(b.said)})" for v, b in entries)
                check = (f"Different speakers give different values: {listed}. Showing the newest. "
                         "It may have changed, one may be wrong, or they may be about different things.")
                suffix = ""
            else:
                check = f"Values differ: {' / '.join(vals)}. Check the quoted evidence and resolve to one value."
                for src, v, _n, t in c.svs:
                    if t is None:
                        imp = [x.impossible for x in xs if x.src == src and x.value == v and x.impossible]
                        if imp:
                            check += f" ({src} has an impossible date {min(imp)})"
                        elif c.dated and v != c.newest:
                            check += f" ({src} has no date)"
                suffix = ""
            add("value_conflict", k, discrepancy_id("value_conflict", k), vals, xs, (), check, suffix)
        if c.kind == "relationship" and f["relation"] == "supersedes":
            add("superseded", k, discrepancy_id("superseded", k), vals, xs, (),
                f'"{f["entity_name"]}" replaces "{f["target_name"]}". Confirm the earlier decision no longer holds.')
        elif c.kind == "attribute" and not vc and len(vals) >= 2:
            dv = {v: max((sv[3] for sv in c.dated if sv[1] == v), key=lambda t: t[0])
                  for v in {sv[1] for sv in c.dated}}
            if len(dv) >= 2:
                top_t = max(dv.values(), key=lambda t: t[0])
                earlier = sorted((v for v in dv if v != c.cur))
                earlier.sort(key=functools.cmp_to_key(lambda a, b: _newest_first(dv[a], dv[b])))
                check = (f"{f['attribute']} changed to {c.cur} on {_date(top_t)}; earlier "
                         + ", ".join(f"{v} on {_date(dv[v])}" for v in earlier)
                         + ". Confirm the earlier value no longer holds.")
            else:
                others = " / ".join(v for v in vals if v != c.cur)
                check = f"{f['attribute']} changed to {c.cur}; earlier {others}. Confirm the earlier value no longer holds."
            add("superseded", k, discrepancy_id("superseded", k), vals, xs, (), check)
        if not unstable and len(xs) == 1 and c.first.conf < 0.7:
            add("low_support", k, discrepancy_id("low_support", k), vals, xs, (),
                f'One weak sighting (confidence {str(c.first.conf)}). Confirm "{q}" in {s}.')

    groups = {}
    for idx, (a, b) in enumerate(contradictions):
        if a not in C or b not in C or a == b:
            continue
        ca, cb = C[a], C[b]
        if any(x.subj == cb.subj for x in ca.acts) or any(x.subj == ca.subj for x in cb.acts):
            continue
        if ca.subj in retired or cb.subj in retired:
            continue
        g = frozenset((ca.subj, cb.subj))
        n = (ca.kind == "attribute") + (cb.kind == "attribute")
        if g not in groups or n > groups[g][0]:
            groups[g] = (n, idx, a, b)
    for _n, _idx, a, b in sorted(groups.values(), key=lambda t: t[1]):
        first, second = sorted((a, b), key=lambda key: order[key])
        c1, c2 = C[first], C[second]
        xs = sorted(c1.acts + c2.acts, key=lambda x: x.pos)
        add("contradiction", first, discrepancy_id("contradiction", first + "||" + second),
            sorted((_label(c1), _label(c2))), xs, (),
            f"These claims disagree: {_label(c1)} / {_label(c2)}. Check which one holds now.")

    attr_found = {(C[fd["claim_key"]].subj, fd["source_id"], fd["entity"], fd["row"])
                  for fd in cross_source if fd["claim_key"] in C and C[fd["claim_key"]].kind == "attribute"}
    given = set()
    for fd in cross_source:
        k = fd["claim_key"]
        if k not in C:
            continue
        c = C[k]
        if c.kind == "entity" and (c.subj, fd["source_id"], fd["entity"], fd["row"]) in attr_found:
            continue
        did = discrepancy_id("cross_source", k + "||" + fd["source_id"] + "#" + fd["entity"] + ":" + str(fd["row"]))
        if did in given:
            continue
        given.add(did)
        label = _label(c)
        add("cross_source", k, did,
            sorted((label, f"{fd['entity']} row {fd['row']}: {fd['column']} = {fd['value']}")), c.acts,
            (fd["source_id"],),
            f'The conversations say {label}; {fd["source_id"]} row {fd["row"]} has {fd["column"]} = '
            f'"{fd["value"]}". Check which is right and correct the other.')

    new_events = []

    def emit(did, action, fp, note=None):
        e = {"event_id": _h16(did + "|" + action + "|" + now), "at": now, "discrepancy_id": did,
             "action": action, "actor": "rule:detector", "note": note, "value": None, "fingerprint": fp}
        new_events.append(e)
        return e

    discrepancies = []
    detected = set()
    for kind, key, did, vals, ids, srcs, check, fp in pending:
        detected.add(did)
        h = hist.get(did, [])
        made = []
        last = h[-1] if h else None
        if last is None:
            action = "accepted" if kind == "superseded" else "opened"
            made.append(emit(did, action, fp))
            status = "open" if action == "opened" else action
        elif last["action"] == "closed" or (last["action"] in ("resolved", "accepted")
                                            and last["fingerprint"] is not None and last["fingerprint"] != fp):
            made.append(emit(did, "reopened", fp))
            status = "open"
        elif last["action"] in ("resolved", "accepted"):
            status = last["action"]
        else:
            status = "open"
        opens = [e["at"] for e in h + made if e["action"] in ("opened", "reopened")]
        discrepancies.append(Discrepancy(did, kind, key, status, vals, ids, srcs, check, (opens or [None])[-1]))
    for did, h in hist.items():
        if h[-1]["action"] in ("opened", "reopened") and did not in detected:
            emit(did, "closed", None, "no longer observed")

    return Detection(claims, values, discrepancies, new_events)
