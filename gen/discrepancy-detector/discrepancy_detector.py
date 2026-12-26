"""Discrepancy Detector: finds where the facts in the ledger disagree."""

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

VALUE_KINDS = ("value_conflict", "superseded", "low_support")
KINDS = ("unstable", "value_conflict", "superseded", "low_support", "dropped", "contradiction", "cross_source")

MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8,
    "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}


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


# ---------------------------------------------------------------- loading

def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


def _load_fact_ledger(repo_root):
    base = os.path.join(repo_root, "gen", "fact-ledger")
    if not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", "fact-ledger")
    path = os.path.realpath(os.path.join(base, "fact_ledger.py"))
    mod = sys.modules.get("fact_ledger")
    if mod is not None and os.path.realpath(getattr(mod, "__file__", None) or "") == path:
        return mod
    spec = importlib.util.spec_from_file_location("fact_ledger", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["fact_ledger"] = mod
    spec.loader.exec_module(mod)
    return mod


def _get(o, k):
    if isinstance(o, dict):
        return o.get(k)
    return getattr(o, k, None)


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def discrepancy_id(kind, claim_key):
    return _sha16(kind + "|" + claim_key)


# ---------------------------------------------------------------- canonical

_MON = r"([^\W\d_]+)\.?"
_DAY = r"([0-9]{1,2})(?:st|nd|rd|th)?"
_YEAR = r"([0-9]{4})"
_MULTIPLIERS = {"k", "m", "mm", "b", "bn", "mn"}


def _ymd(y, m, d):
    try:
        datetime.date(int(y), m, int(d))
    except ValueError:
        return None
    return "%s-%02d-%02d" % (y, m, int(d))


def canonical(text):
    m = re.fullmatch(r"([0-9]{4})([-/])([0-9]{1,2})\2([0-9]{1,2})", text)
    if m:
        r = _ymd(m.group(1), int(m.group(3)), m.group(4))
        if r:
            return r
    m = re.fullmatch(r"([0-9]{4})-([0-9]{1,2})", text)
    if m and 1 <= int(m.group(2)) <= 12:
        return "%s-%02d" % (m.group(1), int(m.group(2)))
    for pat, mi, di, yi in (
        (_MON + " " + _DAY + ",? " + _YEAR, 1, 2, 3),
        (_DAY + " " + _MON + ",? " + _YEAR, 2, 1, 3),
    ):
        m = re.fullmatch(pat, text)
        if m and m.group(mi) in MONTHS:
            r = _ymd(m.group(yi), MONTHS[m.group(mi)], m.group(di))
            if r:
                return r
    m = re.fullmatch(_MON + ",? " + _YEAR, text)
    if m and m.group(1) in MONTHS:
        return "%s-%02d" % (m.group(2), MONTHS[m.group(1)])
    m = re.fullmatch(r"(-?[0-9]+(?:\.[0-9]+)?) ?((?:[^\W\d_]|%)+)", text)
    if m and m.group(2) not in _MULTIPLIERS:
        return m.group(1) + " " + m.group(2)
    return text


# ---------------------------------------------------------------- said times

_PLEN = {"time": 16, "day": 10, "month": 7, "year": 4}
_DLEN = {"time": 10, "day": 10, "month": 7, "year": 4}


def _same(a, b):
    n = min(_PLEN[a[1]], _PLEN[b[1]])
    return a[0][:n] == b[0][:n]


def _later(a, b):
    return not _same(a, b) and a[0] > b[0]


def _date(a):
    return a[0][:_DLEN[a[1]]]


_PHRASES = [p.split() for p in ("used to", "previously", "originally", "formerly", "no longer", "instead of")]


def _word(t):
    i, j = 0, len(t)
    while i < j and not t[i].isalnum():
        i += 1
    while j > i and not t[j - 1].isalnum():
        j -= 1
    return t[i:j].casefold()


def _gap_ok(w):
    return not any(c.isdigit() for c in w) and w not in ("now", "to", "is")


def _occurs(words, start, target):
    acc = ""
    for w in words[start:]:
        acc += w.replace(",", "")
        if acc == target:
            return True
        if not target.startswith(acc):
            return False
    return False


def _marked_past(quote, value):
    words = [_word(t) for t in quote.split()]
    target = value.casefold().replace(" ", "").replace(",", "")
    for i in range(len(words)):
        for p in _PHRASES:
            if words[i:i + len(p)] == p:
                k = i + len(p)
                for m in range(4):
                    if _occurs(words, k + m, target):
                        return True
                    if not all(_gap_ok(w) for w in words[k + m:k + m + 1]):
                        break
    return False


def _after(o, b):
    if (o.st is None) != (b.st is None):
        return o.st is not None
    if o.st is not None and not _same(o.st, b.st):
        return o.st[0] > b.st[0]
    return o.start >= b.start


def _said_last(lst):
    best = lst[0]
    for o in lst[1:]:
        if _after(o, best):
            best = o
    return best


def _pick(lst):
    best = lst[0]
    for x in lst[1:]:
        if _later(x.st, best.st) or (_same(x.st, best.st) and (x.source, -x.start) <= (best.source, -best.start)):
            best = x
    return best


def _cmp_entries(a, b):
    if _later(a[1].st, b[1].st):
        return -1
    if _later(b[1].st, a[1].st):
        return 1
    return (a[0] > b[0]) - (a[0] < b[0])


def _most(cnt):
    return min(cnt, key=lambda k: (-cnt[k], k))


def _mp(r):
    return (_get(r, "model"), _get(r, "prompt_version"))


def _label(c):
    s = '%s "%s"' % (c.entity_type, c.entity_name)
    if c.kind == "attribute":
        s += ": %s = %s" % (c.subject, c.current_value)
    elif c.kind == "relationship":
        s += ' %s "%s"' % (c.subject, c.target_name)
    return s


# ---------------------------------------------------------------- detect

def detect(ledger, current, *, now, contradictions=(), cross_source=(), judgments=None,
           said=None, names=None, repo_root="."):
    fl = _load_fact_ledger(repo_root)
    normalize = fl.normalize
    claim_key = fl.claim_key
    judgments = judgments or {}
    said = said or {}
    names = names or {}

    runs = list(_get(ledger, "runs"))
    observations = list(_get(ledger, "observations"))
    events = list(_get(ledger, "events"))
    run_by = {_get(r, "run_id"): r for r in runs}

    # active runs
    latest = {}
    for r in runs:
        s = _get(r, "source_id")
        if s in current and _get(r, "content_hash") == current[s] and (
                s not in latest or _get(r, "started_at") >= _get(latest[s], "started_at")):
            latest[s] = r
    active_runs = {}
    run_src = {}
    for r in runs:
        s = _get(r, "source_id")
        run_src[_get(r, "run_id")] = s
        if s in latest and _get(r, "content_hash") == current[s] and _mp(r) == _mp(latest[s]):
            active_runs.setdefault(s, []).append(_get(r, "run_id"))
    active = {rid for rs in active_runs.values() for rid in rs}

    now_plus = (datetime.datetime.strptime(now, "%Y-%m-%dT%H:%M:%SZ")
                + datetime.timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")

    # observations
    obs_all = []
    for i, o in enumerate(observations):
        f = _get(o, "fact")
        x = SimpleNamespace()
        x.i = i
        x.id = _get(o, "observation_id")
        x.run = _get(o, "run_id")
        r = run_by[x.run]
        x.source = _get(r, "source_id")
        x.started = _get(r, "started_at")
        x.active = x.run in active
        x.ck = _get(o, "claim_key")
        x.fact = f
        x.kind = f.get("kind")
        raw = "true"
        x.value = "true"
        if x.kind == "attribute":
            v = f.get("value")
            raw = ("true" if v else "false") if isinstance(v, bool) else str(v)
            x.value = canonical(normalize(raw))
        x.subj = _get(o, "entity_key") or claim_key(
            {"kind": "entity", "entity_type": f.get("entity_type"), "entity_name": f.get("entity_name")})
        x.tgt = None
        if x.kind == "relationship":
            x.tgt = _get(o, "target_key") or claim_key(
                {"kind": "entity", "entity_type": f.get("target_type"), "entity_name": f.get("target_name")})
        ev = f.get("evidence")
        x.quote = ev.get("quote")
        x.conf = ev.get("confidence")
        x.start = (ev.get("location") or {}).get("start")
        if x.start is None:
            x.start = -1
        x.st = None
        x.impossible = None
        x.speaker = None
        entry = said.get(x.source, {}).get(_get(o, "message_id"))
        if entry is not None:
            t = entry[0]
            if len(entry) > 2 and isinstance(entry[2], str) and entry[2]:
                x.speaker = entry[2]
            if t > now_plus or t < "1990-01-01T00:00:00Z":
                x.impossible = t
            else:
                x.st = (t, entry[1])
        if x.kind == "attribute" and _marked_past(x.quote, raw):
            x.st = None
        obs_all.append(x)

    act_by = {}
    all_by = {}
    for x in obs_all:
        all_by.setdefault(x.ck, []).append(x)
        if x.active:
            act_by.setdefault(x.ck, []).append(x)
    retired = {x.tgt for x in obs_all
               if x.active and x.kind == "relationship" and normalize(x.fact.get("relation")) == "supersedes"}

    last_ev = {}
    for e in events:
        last_ev[_get(e, "discrepancy_id")] = e

    def latest_res(ids):
        found = None
        for e in events:
            if _get(e, "discrepancy_id") in ids and _get(e, "action") == "resolved" and _get(e, "value") is not None:
                found = e
        return found

    def newer(ck, res):
        at = _get(res, "at")
        prior = [x.st for x in all_by[ck] if x.started <= at and x.st is not None]
        best = None
        for x in act_by[ck]:
            if (x.started > at and x.st is not None and all(_later(x.st, p) for p in prior)
                    and x.value != _get(res, "value")):
                if best is None or not _later(best.st, x.st):
                    best = x
        return best

    # claims
    claims = []
    info = {}
    subj = {}
    tgt = {}
    for ck in act_by:
        obs = act_by[ck]
        x0 = obs[0]
        f = x0.fact
        subj[ck] = x0.subj
        tgt[ck] = x0.tgt
        sources = sorted({x.source for x in obs})
        group = [r for s in sources for r in active_runs[s]]
        by_run = {}
        for x in obs:
            if x.subj not in retired:
                by_run.setdefault(x.run, []).append(x)
        if not by_run:
            for x in obs:
                by_run.setdefault(x.run, []).append(x)
        standing = {r: _said_last(lst).value for r, lst in by_run.items()}
        svs = []
        for s in sorted({run_src[r] for r in standing}):
            cnt = Counter(standing[r] for r in active_runs[s] if r in standing)
            v = _most(cnt)
            t = None
            for x in obs:
                if x.source == s and x.value == v and x.st is not None and (t is None or _later(x.st, t)):
                    t = x.st
            svs.append(SimpleNamespace(s=s, v=v, n=cnt[v], t=t, distinct=len(cnt)))
        dated = [sv for sv in svs if sv.t is not None]
        newest = None
        ties = []
        if dated:
            best = dated[0]
            for sv in dated[1:]:
                if _later(sv.t, best.t):
                    best = sv
            ties = [sv for sv in dated if _same(sv.t, best.t)]
            tc = Counter()
            for sv in ties:
                tc[sv.v] += sv.n
            newest = _most(tc)

        res = None
        reop = None
        if x0.kind == "attribute":
            ids = {discrepancy_id(k, ck) for k in VALUE_KINDS}
            base = {i for i in ids if _get(last_ev.get(i), "action") == "resolved"}
            r1 = latest_res(base | {discrepancy_id("value_conflict", ck)})
            if r1 is not None and newer(ck, r1) is not None:
                res = r1
            else:
                res = latest_res(base)
            if res is not None:
                reop = newer(ck, res)

        j = judgments.get(ck)
        verdict = _get(j, "verdict")
        if res is not None:
            cv = _get(res, "value")
        elif verdict == "same" and _get(j, "value") is not None:
            cv = canonical(normalize(_get(j, "value")))
        elif newest is not None:
            cv = newest
        else:
            gc = Counter(standing[r] for r in group if r in standing)
            cv = min({sv.v for sv in svs}, key=lambda k: (-gc[k], k))

        support = len({x.run for x in obs})
        starts = [x.started for x in all_by[ck]]
        claim = Claim(ck, x0.kind, f.get("entity_type"), f.get("entity_name"),
                      {"attribute": f.get("attribute"), "relationship": f.get("relation")}.get(x0.kind),
                      f.get("target_name"), cv, support, len(group), min(starts), max(starts))
        claims.append(claim)
        info[ck] = SimpleNamespace(obs=obs, svs=svs, dated=dated, newest=newest, ties=ties, res=res,
                                   reop=reop, verdict=verdict, claim=claim,
                                   unstable=len(group) >= 2 and 0 < support < len(group))

    # dropped claims
    prev_runs = {}
    for s in active_runs:
        pv = None
        for r in runs:
            if _get(r, "source_id") == s and _get(r, "content_hash") != current[s] and (
                    pv is None or _get(r, "started_at") >= _get(pv, "started_at")):
                pv = r
        if pv is not None:
            prev_runs[s] = [_get(r, "run_id") for r in runs
                            if _get(r, "source_id") == s and _get(r, "content_hash") == _get(pv, "content_hash")
                            and _mp(r) == _mp(pv)]
    dropped_src = set()
    for s, rs in prev_runs.items():
        common = set.intersection(*[{x.ck for x in obs_all if x.run == r} for r in rs])
        for k in common - set(act_by):
            dropped_src.add((s, k))
    drop_by = {}
    for x in obs_all:
        if x.run in prev_runs.get(x.source, ()) and (x.source, x.ck) in dropped_src:
            drop_by.setdefault(x.ck, []).append(x)
    for ck, pobs in drop_by.items():
        x0 = pobs[0]
        f = x0.fact
        subj[ck] = x0.subj
        tgt[ck] = x0.tgt
        starts = [x.started for x in all_by[ck]]
        claims.append(Claim(ck, x0.kind, f.get("entity_type"), f.get("entity_name"),
                            {"attribute": f.get("attribute"), "relationship": f.get("relation")}.get(x0.kind),
                            f.get("target_name"), _most(Counter(x.value for x in pobs)), 0,
                            len(active_runs[x0.source]), min(starts), max(starts)))

    claim_map = {c.claim_key: c for c in claims}
    claim_index = {c.claim_key: i for i, c in enumerate(claims)}

    # values
    cv_map = {}
    for x in obs_all:
        if x.ck in claim_map:
            e = cv_map.setdefault((x.ck, x.value), [0, x.started, x.started])
            e[0] += 1
            e[1] = min(e[1], x.started)
            e[2] = max(e[2], x.started)
    values = [ClaimValue(ck, v, n, a, b) for (ck, v), (n, a, b) in cv_map.items()]

    def plabel(x):
        return x.source if x.speaker is None else names.get(x.speaker, x.speaker)

    # discrepancies
    detected = []

    def add(kind, ck, vals, oobs, check, fp, did=None):
        detected.append(SimpleNamespace(
            did=did or discrepancy_id(kind, ck), kind=kind, ck=ck, values=vals,
            oids=[x.id for x in oobs], sids=sorted({x.source for x in oobs}), check=check,
            fp="|".join(vals) if fp is None else fp))

    for ck, d in info.items():
        c = d.claim
        obs = d.obs
        x0 = obs[0]
        q, s = x0.quote, x0.source
        vals = sorted({x.value for x in obs})
        if d.unstable and not (c.kind != "entity" and (
                (subj[ck] in info and info[subj[ck]].unstable) or (tgt[ck] in info and info[tgt[ck]].unstable))):
            add("unstable", ck, vals, obs,
                'Seen in %d of %d passes. Re-read "%s" in %s and confirm or reject: %s "%s".'
                % (c.support, c.runs, q, s, c.entity_type, c.entity_name), None)
        conflict = False
        newest = d.newest
        if c.kind == "attribute":
            newest_speakers = {x.speaker for x in obs if x.st is not None and x.value == newest}
            rivals = [x for x in obs if x.st is not None and x.subj not in retired and x.value != newest
                      and (x.speaker is None or x.speaker not in newest_speakers)]
            undated = [sv for sv in d.svs if sv.t is None]
            has_rival = bool(d.dated and rivals)
            conflict = d.verdict not in ("same", "different") and (
                any(sv.distinct >= 2 for sv in d.svs)
                or (bool(d.dated) and (len({sv.v for sv in d.ties}) >= 2
                                       or any(sv.v != newest for sv in undated) or has_rival))
                or (not d.dated and len({sv.v for sv in d.svs}) >= 2)
                or d.reop is not None)
            if conflict:
                fp = None
                if d.reop is not None:
                    fp = "|".join(vals) + "|after " + d.reop.id
                    check = "You resolved this to %s on %s. A newer statement on %s says %s." % (
                        _get(d.res, "value"), _get(d.res, "at")[:10], _date(d.reop.st), d.reop.value)
                elif has_rival:
                    filt = [x for x in obs if x.st is not None and x.subj not in retired]
                    picks = [(v, _pick([x for x in filt if x.value == v])) for v in {x.value for x in filt}]
                    picks.sort(key=functools.cmp_to_key(_cmp_entries))
                    check = ("Different speakers give different values: %s. Showing the newest. It may have "
                             "changed, one may be wrong, or they may be about different things."
                             % " and ".join("%s (%s, %s)" % (v, o.source, _date(o.st)) for v, o in picks))
                else:
                    check = ("Values differ: %s. Check the quoted evidence and resolve to one value."
                             % " / ".join(vals))
                    for sv in undated:
                        imp = [x.impossible for x in obs
                               if x.source == sv.s and x.value == sv.v and x.impossible is not None]
                        if imp:
                            check += " (%s has an impossible date %s)" % (sv.s, min(imp))
                        elif newest is not None and sv.v != newest:
                            check += " (%s has no date)" % sv.s
                add("value_conflict", ck, vals, obs, check, fp)
        if c.kind == "relationship" and normalize(c.subject) == "supersedes":
            add("superseded", ck, vals, obs,
                '"%s" replaces "%s". Confirm the earlier decision no longer holds.'
                % (c.entity_name, c.target_name), None)
        elif c.kind == "attribute" and not conflict and len(vals) >= 2:
            filt = [x for x in obs if x.st is not None and x.subj not in retired]
            fvals = {x.value for x in filt}
            if len(fvals) >= 2:
                picks = {v: _pick([x for x in filt if x.value == v]) for v in fvals}
                head = picks[newest]
                others = sorted([(v, o) for v, o in picks.items() if v != newest],
                                key=functools.cmp_to_key(_cmp_entries))
                check = "%s gave %s on %s, after %s. Confirm the earlier value no longer holds." % (
                    plabel(head), newest, _date(head.st),
                    ", ".join("%s on %s" % (v, _date(o.st)) for v, o in others))
            else:
                check = "%s was given as %s, after %s. Confirm the earlier value no longer holds." % (
                    c.subject, c.current_value, " / ".join(v for v in vals if v != c.current_value))
            add("superseded", ck, vals, obs, check, None)
        if not d.unstable and len(obs) == 1 and x0.conf < 0.7:
            add("low_support", ck, vals, obs,
                'One weak sighting (confidence %s). Confirm "%s" in %s.' % (str(x0.conf), q, s), None)

    for ck, pobs in drop_by.items():
        x0 = pobs[0]
        if x0.kind != "entity" and (x0.subj in drop_by or x0.tgt in drop_by):
            continue
        add("dropped", ck, sorted({x.value for x in pobs}), pobs,
            'Seen in every pass of the previous version of %s but in none of the current one. '
            'Check whether "%s" was removed or missed.' % (x0.source, x0.quote), None)

    seen_pairs = set()
    kept = {}
    for n, pair in enumerate(contradictions):
        a, b = pair[0], pair[1]
        if a not in claim_map or b not in claim_map or a == b:
            continue
        sa, sb = subj[a], subj[b]
        if (any(x.subj == sb for x in act_by.get(a, [])) or any(x.subj == sa for x in act_by.get(b, []))
                or sa in retired or sb in retired):
            continue
        p = frozenset((a, b))
        if p in seen_pairs:
            continue
        seen_pairs.add(p)
        g = frozenset((sa, sb))
        na = (claim_map[a].kind == "attribute") + (claim_map[b].kind == "attribute")
        if g not in kept or na > kept[g][1]:
            kept[g] = (n, na, a, b)
    for n, na, a, b in sorted(kept.values()):
        first, second = sorted((a, b), key=lambda k: claim_index[k])
        la, lb = _label(claim_map[first]), _label(claim_map[second])
        oobs = sorted(act_by.get(first, []) + act_by.get(second, []), key=lambda x: x.i)
        add("contradiction", first, sorted([la, lb]), oobs,
            "These claims disagree: %s / %s. Check which one holds now." % (la, lb), None,
            did=discrepancy_id("contradiction", first + "||" + second))

    attr_find = set()
    for fd in cross_source:
        ck = _get(fd, "claim_key")
        if ck in claim_map and claim_map[ck].kind == "attribute":
            attr_find.add((subj[ck], _get(fd, "source_id"), _get(fd, "entity"), _get(fd, "row")))
    cross_ids = set()
    for fd in cross_source:
        ck = _get(fd, "claim_key")
        if ck not in claim_map:
            continue
        src, ent, row = _get(fd, "source_id"), _get(fd, "entity"), _get(fd, "row")
        if claim_map[ck].kind == "entity" and (subj[ck], src, ent, row) in attr_find:
            continue
        did = discrepancy_id("cross_source", ck + "||" + src + "#" + ent + ":" + str(row))
        if did in cross_ids:
            continue
        cross_ids.add(did)
        label = _label(claim_map[ck])
        column, value = _get(fd, "column"), _get(fd, "value")
        oobs = act_by.get(ck, [])
        add("cross_source", ck, sorted([label, "%s row %s: %s = %s" % (ent, row, column, value)]), oobs,
            'The conversations say %s; %s row %s has %s = "%s". Check which is right and correct the other.'
            % (label, src, row, column, value), None, did=did)
        detected[-1].sids = sorted({x.source for x in oobs} | {src})

    # status and events
    new_events = []

    def emit(did, action, fp, note=None):
        new_events.append({
            "event_id": _sha16(did + "|" + action + "|" + now), "at": now, "discrepancy_id": did,
            "action": action, "actor": "rule:detector", "note": note, "value": None, "fingerprint": fp})

    discrepancies = []
    for d in detected:
        last = last_ev.get(d.did)
        action = _get(last, "action")
        status = "open"
        if last is None:
            emit(d.did, "accepted" if d.kind == "superseded" else "opened", d.fp)
            status = "accepted" if d.kind == "superseded" else "open"
        elif action == "closed":
            emit(d.did, "reopened", d.fp)
        elif action in ("resolved", "accepted"):
            lf = _get(last, "fingerprint")
            if lf is not None and lf != d.fp:
                emit(d.did, "reopened", d.fp)
            else:
                status = action
        ats = [_get(e, "at") for e in events + new_events
               if _get(e, "discrepancy_id") == d.did and _get(e, "action") in ("opened", "reopened")]
        discrepancies.append(Discrepancy(d.did, d.kind, d.ck, status, d.values, d.oids, d.sids, d.check,
                                         ats[-1] if ats else None))

    detected_ids = {d.did for d in detected}
    for did, e in last_ev.items():
        if _get(e, "action") in ("opened", "reopened") and did not in detected_ids:
            emit(did, "closed", None, "no longer observed")

    return Detection(claims, values, discrepancies, new_events)
