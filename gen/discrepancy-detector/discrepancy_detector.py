"""Discrepancy detector: finds where the facts of a fact ledger disagree."""

import datetime
import functools
import hashlib
import importlib.util
import os
import re
import sys
import types
from dataclasses import dataclass

VALUE_KINDS = ("value_conflict", "superseded", "low_support")
KINDS = ("unstable", "value_conflict", "superseded", "low_support", "dropped", "contradiction", "cross_source",
         "correction_conflict")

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
    first_seen: object
    last_seen: object
    entered: int = 0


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


_DEP_NAME = "fact_ledger"
_DEP_SLUG = "fact-ledger"


def _g(obj, name):
    if isinstance(obj, dict):
        return obj.get(name)
    return getattr(obj, name, None)


def _tool_root():
    here = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(here) == "gen":
            return os.path.dirname(here)
        parent = os.path.dirname(here)
        if parent == here:
            return here
        here = parent


def _load_fact_ledger(repo_root):
    base = os.path.join(repo_root, "gen", _DEP_SLUG)
    if not os.path.isdir(base):
        base = os.path.join(_tool_root(), "gen", _DEP_SLUG)
    path = os.path.realpath(os.path.join(base, _DEP_NAME + ".py"))
    mod = sys.modules.get(_DEP_NAME)
    if mod is not None and os.path.realpath(getattr(mod, "__file__", None) or "") == path:
        return mod
    spec = importlib.util.spec_from_file_location(_DEP_NAME, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[_DEP_NAME] = mod
    spec.loader.exec_module(mod)
    return mod


def discrepancy_id(kind, claim_key):
    return hashlib.sha256((kind + "|" + claim_key).encode("utf-8")).hexdigest()[:16]


# ---------------------------------------------------------------- canonical

_GROUPED = r"-?[1-9]\d{0,2}(?:,\d{3})+(?:\.\d+)?"
_MW = r"([^\W\d_]+)\.?"
_DW = r"(\d{1,2})(?:st|nd|rd|th)?"
_YW = r"(\d{4})"
_RE1 = re.compile(r"(\d{4})([-/])(\d{1,2})\2(\d{1,2})")
_RE2 = re.compile(r"(\d{4})-(\d{1,2})")
_RE3A = re.compile(_MW + " " + _DW + ",? " + _YW)
_RE3B = re.compile(_DW + " " + _MW + ",? " + _YW)
_RE4 = re.compile(_MW + ",? " + _YW)
_RE5 = re.compile("(" + _GROUPED + r"|-?\d+(?:\.\d+)?) ?((?:[^\W\d_]|%)+)")
_RE6 = re.compile("([$€£]?)(" + _GROUPED + ")")
_MULTIPLIERS = {"k", "m", "mm", "b", "bn", "mn"}


def _cal(year, month, day):
    try:
        datetime.date(int(year), int(month), int(day))
    except ValueError:
        return None
    return "%s-%02d-%02d" % (year, int(month), int(day))


def canonical(text):
    m = _RE1.fullmatch(text)
    if m:
        r = _cal(m[1], m[3], m[4])
        if r:
            return r
    m = _RE2.fullmatch(text)
    if m:
        r = _cal(m[1], m[2], 1)
        if r:
            return r[:7]
    for rx, mi, di, yi in ((_RE3A, 1, 2, 3), (_RE3B, 2, 1, 3)):
        m = rx.fullmatch(text)
        if m and m[mi] in MONTHS:
            r = _cal(m[yi], MONTHS[m[mi]], m[di])
            if r:
                return r
    m = _RE4.fullmatch(text)
    if m and m[1] in MONTHS:
        r = _cal(m[2], MONTHS[m[1]], 1)
        if r:
            return r[:7]
    m = _RE5.fullmatch(text)
    if m and m[2] not in _MULTIPLIERS:
        return m[1].replace(",", "") + " " + m[2]
    m = _RE6.fullmatch(text)
    if m:
        return m[1] + m[2].replace(",", "")
    return text


# ---------------------------------------------------------------- said times

_PLEN = {"time": 16, "day": 10, "month": 7, "year": 4}
_DLEN = {"time": 10, "day": 10, "month": 7, "year": 4}


def _same(a, b):
    n = min(_PLEN[a[1]], _PLEN[b[1]])
    return a[0][:n] == b[0][:n]


def _later(a, b):
    return not _same(a, b) and a[0] > b[0]


def _said_date(t):
    return t[0][:_DLEN[t[1]]]


def _better(c, b, by_source=False):
    if (c.t is None) != (b.t is None):
        return b.t is None
    if c.t is not None:
        if _later(c.t, b.t):
            return True
        if _later(b.t, c.t):
            return False
        if by_source and c.source != b.source:
            return c.source < b.source
    return c.start >= b.start


def _said_last(lst, by_source=False):
    best = None
    for o in lst:
        if best is None or _better(o, best, by_source):
            best = o
    return best


def _time_order(picks):
    def cmp(a, b):
        if _later(picks[a].t, picks[b].t):
            return -1
        if _later(picks[b].t, picks[a].t):
            return 1
        return (a > b) - (a < b)
    return functools.cmp_to_key(cmp)


_PAST = (("used", "to"), ("previously",), ("originally",), ("formerly",), ("no", "longer"), ("instead", "of"))
_STOP = {"now", "to", "is"}
_EDGE = re.compile(r"^[\W_]+|[\W_]+$")


def _words(text):
    out = []
    for w in text.split():
        w = _EDGE.sub("", w).casefold()
        if w:
            out.append(w)
    return out


def _occurs(words, start, target):
    acc = ""
    for w in words[start:]:
        acc += w.replace(",", "")
        if acc == target:
            return True
        if len(acc) >= len(target):
            return False
    return False


def _bad_gap(w):
    return any(ch.isdigit() for ch in w) or w in _STOP


def _marked_past(quote, value):
    target = "".join(value.casefold().split()).replace(",", "")
    words = _words(quote)
    for i in range(len(words)):
        for phrase in _PAST:
            if tuple(words[i:i + len(phrase)]) != phrase:
                continue
            j = i + len(phrase)
            for k in range(4):
                gap = words[j:j + k]
                if len(gap) < k or any(_bad_gap(w) for w in gap):
                    break
                if _occurs(words, j + k, target):
                    return True
    return False


def _text(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    return str(v)


def _subject(fact):
    kind = fact.get("kind")
    if kind == "attribute":
        return fact.get("attribute")
    if kind == "relationship":
        return fact.get("relation")
    return None


def _label(c):
    s = '%s "%s"' % (c.entity_type, c.entity_name)
    if c.kind == "attribute":
        s += ": %s = %s" % (c.subject, c.current_value)
    elif c.kind == "relationship":
        s += ' %s "%s"' % (c.subject, c.target_name)
    return s


def _fp_match(saved, cur):
    if saved == cur:
        return True
    parts = saved.split("|")
    tail = []
    if parts[-1].startswith("after "):
        tail = [parts.pop()]
    return "|".join(sorted({canonical(p) for p in parts}) + tail) == cur


def _mp(run):
    return (_g(run, "model"), _g(run, "prompt_version"))


# ---------------------------------------------------------------- detect

def detect(ledger, current, *, now, contradictions=(), cross_source=(), judgments=None, said=None,
           names=None, closing_notes=None, disputes=(), repo_root="."):
    fl = _load_fact_ledger(repo_root)
    normalize = _g(fl, "normalize")
    claim_key = _g(fl, "claim_key")
    judgments = judgments or {}
    said = said or {}
    names = names or {}
    closing_notes = closing_notes or {}

    runs = list(_g(ledger, "runs"))
    observations = list(_g(ledger, "observations"))
    events = list(_g(ledger, "events"))
    run_by_id = {_g(r, "run_id"): r for r in runs}
    run_src = {_g(r, "run_id"): _g(r, "source_id") for r in runs}

    # active runs
    active = set()
    for s, h in current.items():
        best = None
        for r in runs:
            if (_g(r, "source_id") == s and _g(r, "content_hash") == h and _g(r, "kind") != "correction"
                    and (best is None or _g(r, "started_at") >= _g(best, "started_at"))):
                best = r
        for r in runs:
            if (_g(r, "source_id") == s and _g(r, "content_hash") == h
                    and (_g(r, "kind") == "correction" or _mp(r) == _mp(best))):
                active.add(_g(r, "run_id"))
    active_runs = [r for r in runs if _g(r, "run_id") in active]

    # observation details
    now_dt = datetime.datetime.strptime(now, "%Y-%m-%dT%H:%M:%SZ")
    latest_ok = (now_dt + datetime.timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    infos = []
    for i, ob in enumerate(observations):
        f = _g(ob, "fact")
        kind = f.get("kind")
        rid = _g(ob, "run_id")
        run = run_by_id[rid]
        ev = f.get("evidence") or {}
        loc = ev.get("location") or {}
        st = loc.get("start")
        o = types.SimpleNamespace()
        o.i = i
        o.id = _g(ob, "observation_id")
        o.key = _g(ob, "claim_key")
        o.fact = f
        o.kind = kind
        o.run_id = rid
        o.active = rid in active
        o.source = _g(run, "source_id")
        o.started = _g(run, "started_at")
        o.start = -1 if st is None else st
        o.quote = ev.get("quote")
        o.conf = ev.get("confidence")
        o.value = canonical(normalize(_text(f.get("value")))) if kind == "attribute" else "true"
        o.subj = _g(ob, "entity_key") or claim_key(
            {"kind": "entity", "entity_type": f.get("entity_type"), "entity_name": f.get("entity_name")})
        o.target = (_g(ob, "target_key") or claim_key(
            {"kind": "entity", "entity_type": f.get("target_type"), "entity_name": f.get("target_name")})
        ) if kind == "relationship" else None
        o.entered = _g(ob, "entered_by") is not None
        o.speaker = None
        o.raw_t = None
        o.impossible = None
        src_said = said.get(o.source)
        mid = _g(ob, "message_id")
        if src_said is not None and mid in src_said:
            entry = src_said[mid]
            sp = entry[2] if len(entry) > 2 else None
            o.speaker = sp if isinstance(sp, str) and sp else None
            tm = entry[0]
            if tm > latest_ok or tm < "1990-01-01T00:00:00Z":
                o.impossible = tm
            else:
                o.raw_t = (tm, entry[1])
        o.past = kind == "attribute" and _marked_past(o.quote or "", _text(f.get("value")))
        o.t = None if o.past else o.raw_t
        infos.append(o)

    by_key = {}
    act_by_key = {}
    for o in infos:
        by_key.setdefault(o.key, []).append(o)
        if o.active:
            act_by_key.setdefault(o.key, []).append(o)

    retired = {o.target for o in infos
               if o.active and o.kind == "relationship" and normalize(o.fact.get("relation")) == "supersedes"}

    ev_by_id = {}
    for e in events:
        ev_by_id.setdefault(_g(e, "discrepancy_id"), []).append(e)

    def resolution(key, with_vc):
        ids = set()
        for k in VALUE_KINDS:
            did = discrepancy_id(k, key)
            evs = ev_by_id.get(did)
            if (evs and _g(evs[-1], "action") == "resolved") or (with_vc and k == "value_conflict"):
                ids.add(did)
        best = None
        for e in events:
            if (_g(e, "discrepancy_id") in ids and _g(e, "action") == "resolved"
                    and _g(e, "value") is not None):
                best = e
        return best

    def newer(allo, act, res):
        at = _g(res, "at")
        rv = canonical(normalize(_g(res, "value")))
        prior = [o.t for o in allo if o.t is not None and o.started <= at]
        best = None
        for o in act:
            if (o.started > at and o.t is not None and o.value != rv
                    and all(_later(o.t, p) for p in prior)
                    and (best is None or not _later(best.t, o.t))):
                best = o
        return best

    def seen(key):
        times = [o.started for o in by_key[key]]
        return min(times), max(times)

    # claims with active observations
    A = {}
    for key, act in act_by_key.items():
        first = act[0]
        f = first.fact
        kind = first.kind
        allo = by_key[key]
        srcs = {o.source for o in act}
        group = [_g(r, "run_id") for r in active_runs
                 if _g(r, "source_id") in srcs and _g(r, "kind") != "correction"]
        gsrcs = {run_src[r] for r in group}
        per_run = {}
        for o in act:
            per_run.setdefault(o.run_id, []).append(o)
        std = {}
        for r, lst in per_run.items():
            o = _said_last([x for x in lst if x.subj not in retired])
            if o is not None:
                std[r] = o.value
        if not std:
            std = {r: _said_last(lst).value for r, lst in per_run.items()}
        src_counts = {}
        for r, v in std.items():
            c = src_counts.setdefault(run_src[r], {})
            c[v] = c.get(v, 0) + 1
        svals = {}
        for s in sorted(src_counts):
            if s in gsrcs:
                c = src_counts[s]
                v = min(c, key=lambda x: (-c[x], x))
                t = None
                for o in act:
                    if o.source == s and o.value == v and o.t is not None and (t is None or _later(o.t, t)):
                        t = o.t
                svals[s] = (v, t)
        dated = [(s, v, t) for s, (v, t) in svals.items() if t is not None]
        newest = None
        same_group = []
        if dated:
            lt = dated[0][2]
            for _, _, t in dated:
                if _later(t, lt):
                    lt = t
            same_group = [(s, v) for s, v, t in dated if _same(t, lt)]
            cnt = {}
            for s, v in same_group:
                cnt[v] = cnt.get(v, 0) + src_counts[s][v]
            newest = min(cnt, key=lambda x: (-cnt[x], x))
        undated_sv = sorted((s, v) for s, (v, t) in svals.items() if t is None)
        svset = sorted({v for v, _ in svals.values()})

        def gcount(v):
            return sum(1 for r in group if std.get(r) == v)

        majority = min(svset, key=lambda v: (-gcount(v), v), default=None)

        jd = judgments.get(key)
        verdict = _g(jd, "verdict")
        judged = verdict in ("same", "different")
        res = None
        reo = None
        if kind == "attribute":
            r2 = resolution(key, True)
            if r2 is not None and not judged and newer(allo, act, r2) is not None:
                res = r2
            else:
                res = resolution(key, False)
            if res is not None:
                reo = newer(allo, act, res)

        if res is not None:
            cv = _g(res, "value")
        elif verdict == "same" and _g(jd, "value") is not None:
            cv = canonical(normalize(_g(jd, "value")))
        elif newest is not None:
            cv = newest
        else:
            cv = majority

        fs, ls = seen(key)
        claim = Claim(key, kind, f.get("entity_type"), f.get("entity_name"), _subject(f), f.get("target_name"),
                      cv, len({o.run_id for o in act}), len(group), fs, ls, sum(1 for o in act if o.entered))

        speakers_new = {o.speaker for o in act if o.t is not None and o.value == newest}
        rival = bool(dated) and any(
            o.t is not None and o.subj not in retired and o.value != newest
            and (o.speaker is None or o.speaker not in speakers_new)
            for o in act)
        vc = kind == "attribute" and not judged and (
            any(len(c) >= 2 for c in src_counts.values())
            or (bool(dated) and len({v for _, v in same_group}) >= 2)
            or (bool(dated) and any(v != newest for _, v in undated_sv))
            or rival
            or (not dated and len(svset) >= 2)
            or reo is not None)

        a = types.SimpleNamespace()
        a.claim = claim
        a.act = act
        a.kind = kind
        a.subj = first.subj
        a.target = first.target
        a.newest = newest
        a.dated = dated
        a.undated_sv = undated_sv
        a.res = res
        a.reo = reo
        a.rival = rival
        a.vc = vc
        a.uc = claim.runs >= 2 and 0 < claim.support < claim.runs
        a.values = sorted({o.value for o in act})
        A[key] = a

    # dropped claims
    active_keys = set(act_by_key)
    prev_info = {}
    for s, h in current.items():
        ars = [r for r in active_runs if _g(r, "source_id") == s]
        if not ars:
            continue
        best = None
        for r in runs:
            if (_g(r, "source_id") == s and _g(r, "content_hash") != h
                    and (best is None or _g(r, "started_at") >= _g(best, "started_at"))):
                best = r
        if best is None:
            continue
        prev = {_g(r, "run_id") for r in runs
                if _g(r, "source_id") == s and _g(r, "content_hash") == _g(best, "content_hash")
                and _mp(r) == _mp(best)}
        keys_per = {rid: set() for rid in prev}
        for o in infos:
            if o.run_id in prev:
                keys_per[o.run_id].add(o.key)
        common = set.intersection(*keys_per.values()) - active_keys
        prev_info[s] = (prev, common, len(ars))
    dropped_obs = {}
    for o in infos:
        prev, common, _ = prev_info.get(o.source, (set(), set(), 0))
        if o.run_id in prev and o.key in common:
            dropped_obs.setdefault(o.key, []).append(o)

    D = {}
    for key, pobs in dropped_obs.items():
        first = pobs[0]
        f = first.fact
        cnt = {}
        for o in pobs:
            cnt[o.value] = cnt.get(o.value, 0) + 1
        fs, ls = seen(key)
        claim = Claim(key, first.kind, f.get("entity_type"), f.get("entity_name"), _subject(f),
                      f.get("target_name"), min(cnt, key=lambda x: (-cnt[x], x)), 0,
                      prev_info[first.source][2], fs, ls, 0)
        d = types.SimpleNamespace()
        d.claim = claim
        d.pobs = pobs
        d.kind = first.kind
        d.subj = first.subj
        d.target = first.target
        D[key] = d

    claims = [a.claim for a in A.values()] + [d.claim for d in D.values()]
    claim_by_key = {c.claim_key: c for c in claims}
    claim_idx = {c.claim_key: i for i, c in enumerate(claims)}
    subj_of = {k: a.subj for k, a in A.items()}
    subj_of.update({k: d.subj for k, d in D.items()})
    act_subjs = {k: {o.subj for o in act_by_key.get(k, [])} for k in claim_by_key}

    claimed = set(claim_by_key)
    cv_map = {}
    for o in infos:
        if o.key in claimed:
            k = (o.key, o.value)
            if k not in cv_map:
                cv_map[k] = ClaimValue(o.key, o.value, 0, o.started, o.started)
            item = cv_map[k]
            item.observations += 1
            item.first_seen = min(item.first_seen, o.started)
            item.last_seen = max(item.last_seen, o.started)
    values = list(cv_map.values())

    def speaker_label(o):
        if o.speaker is None:
            return o.source
        return names.get(o.speaker, o.speaker)

    found = []

    def add(kind, key, did, vals, obs, srcs, check, fp):
        found.append((kind, key, did, vals, [o.id for o in obs], srcs, check, fp))

    def uc_key(k):
        return k in A and A[k].uc

    for key, a in A.items():
        c = a.claim
        act = a.act
        q = act[0].quote
        s0 = act[0].source
        vals = a.values
        srcs = sorted({o.source for o in act})
        fp = "|".join(vals)
        echo = a.kind in ("attribute", "relationship") and (
            uc_key(a.subj) or (a.kind == "relationship" and uc_key(a.target)))
        if a.uc and not echo:
            add("unstable", key, discrepancy_id("unstable", key), vals, act, srcs,
                'Seen in %s of %s passes. Re-read "%s" in %s and confirm or reject: %s "%s".'
                % (c.support, c.runs, q, s0, c.entity_type, c.entity_name), fp)
        dset = [o for o in act if o.t is not None and o.subj not in retired]
        if a.vc:
            vfp = fp
            if a.reo is not None:
                vfp = fp + "|after " + a.reo.id
                text = "You resolved this to %s on %s. A newer statement on %s says %s." % (
                    _g(a.res, "value"), _g(a.res, "at")[:10], _said_date(a.reo.t), a.reo.value)
            elif a.rival:
                picks = {}
                for o in dset:
                    if o.value not in picks or _better(o, picks[o.value], True):
                        picks[o.value] = o
                order = sorted(picks, key=_time_order(picks))
                entries = " and ".join("%s (%s, %s)" % (v, picks[v].source, _said_date(picks[v].t))
                                       for v in order)
                text = ("Different speakers give different values: %s. Showing the newest. It may have "
                        "changed, one may be wrong, or they may be about different things." % entries)
            else:
                text = "Values differ: %s. Check the quoted evidence and resolve to one value." % " / ".join(vals)
                for s, v in a.undated_sv:
                    sobs = [o for o in act if o.source == s and o.value == v]
                    imp = sorted(o.impossible for o in sobs if o.impossible is not None)
                    if imp:
                        text += " (%s has an impossible date %s)" % (s, imp[0])
                    elif a.dated and v != a.newest:
                        if all(o.raw_t is not None and o.past for o in sobs):
                            text += " (%s gives it as a past figure)" % s
                        else:
                            text += " (%s has no date)" % s
            add("value_conflict", key, discrepancy_id("value_conflict", key), vals, act, srcs, text, vfp)
        is_sup_rel = a.kind == "relationship" and normalize(c.subject) == "supersedes"
        if is_sup_rel or (a.kind == "attribute" and not a.vc and len(vals) >= 2):
            if is_sup_rel:
                text = '"%s" replaces "%s". Confirm the earlier decision no longer holds.' % (
                    c.entity_name, c.target_name)
            else:
                picks = {}
                for o in dset:
                    if o.value not in picks or _better(o, picks[o.value]):
                        picks[o.value] = o
                if len(picks) >= 2:
                    others = sorted([v for v in picks if v != a.newest], key=_time_order(picks))
                    text = "%s gave %s on %s, after %s. Confirm the earlier value no longer holds." % (
                        speaker_label(picks[a.newest]), a.newest, _said_date(picks[a.newest].t),
                        ", ".join("%s on %s" % (v, _said_date(picks[v].t)) for v in others))
                else:
                    others = [v for v in vals if v != c.current_value]
                    text = "%s was given as %s, after %s. Confirm the earlier value no longer holds." % (
                        c.subject, c.current_value, " / ".join(others))
            add("superseded", key, discrepancy_id("superseded", key), vals, act, srcs, text, fp)
        if not a.uc and len(act) == 1 and act[0].conf < 0.7:
            add("low_support", key, discrepancy_id("low_support", key), vals, act, srcs,
                'One weak sighting (confidence %s). Confirm "%s" in %s.' % (str(act[0].conf), q, s0), fp)

    for key, d in D.items():
        echo = d.kind in ("attribute", "relationship") and (
            d.subj in D or (d.kind == "relationship" and d.target in D))
        if echo:
            continue
        vals = sorted({o.value for o in d.pobs})
        add("dropped", key, discrepancy_id("dropped", key), vals, d.pobs, sorted({o.source for o in d.pobs}),
            'Seen in every pass of the previous version of %s but in none of the current one. '
            'Check whether "%s" was removed or missed.' % (d.pobs[0].source, d.pobs[0].quote), "|".join(vals))

    kept = {}
    for n, pair in enumerate(contradictions):
        a_key, b_key = pair[0], pair[1]
        if a_key not in claim_by_key or b_key not in claim_by_key or a_key == b_key:
            continue
        if subj_of[b_key] in act_subjs[a_key] or subj_of[a_key] in act_subjs[b_key]:
            continue
        if subj_of[a_key] in retired or subj_of[b_key] in retired:
            continue
        grp = frozenset((subj_of[a_key], subj_of[b_key]))
        na = (claim_by_key[a_key].kind == "attribute") + (claim_by_key[b_key].kind == "attribute")
        if grp not in kept or na > kept[grp][3]:
            kept[grp] = (n, a_key, b_key, na)
    for _, a_key, b_key, _ in sorted(kept.values()):
        first, second = sorted((a_key, b_key), key=claim_idx.get)
        obs = sorted(act_by_key.get(first, []) + act_by_key.get(second, []), key=lambda o: o.i)
        l1 = _label(claim_by_key[first])
        l2 = _label(claim_by_key[second])
        vals = sorted([l1, l2])
        add("contradiction", first, discrepancy_id("contradiction", first + "||" + second), vals, obs,
            sorted({o.source for o in obs}),
            "These claims disagree: %s / %s. Check which one holds now." % (l1, l2), "|".join(vals))

    attr_find = set()
    for fd in cross_source:
        k = _g(fd, "claim_key")
        if k in claim_by_key and claim_by_key[k].kind == "attribute":
            attr_find.add((subj_of[k], _g(fd, "source_id"), _g(fd, "entity"), _g(fd, "row")))
    given = set()
    for fd in cross_source:
        k = _g(fd, "claim_key")
        if k not in claim_by_key:
            continue
        sid = _g(fd, "source_id")
        ent = _g(fd, "entity")
        row = _g(fd, "row")
        did = discrepancy_id("cross_source", k + "||" + sid + "#" + ent + ":" + str(row))
        if did in given:
            continue
        c = claim_by_key[k]
        if c.kind == "entity" and (subj_of[k], sid, ent, row) in attr_find:
            continue
        given.add(did)
        obs = act_by_key.get(k, [])
        lab = _label(c)
        vals = sorted([lab, "%s row %s: %s = %s" % (ent, row, _g(fd, "column"), _g(fd, "value"))])
        add("cross_source", k, did, vals, obs, sorted({o.source for o in obs} | {sid}),
            'The conversations say %s; %s row %s has %s = "%s". Check which is right and correct the other.'
            % (lab, sid, row, _g(fd, "column"), _g(fd, "value")), "|".join(vals))

    for dp in disputes:
        k = _g(dp, "claim_key")
        sid = _g(dp, "source_id")
        cs = list(_g(dp, "corrections"))
        did = discrepancy_id("correction_conflict", k + "||" + "|".join(_g(c, "correction_id") for c in cs))
        shown = ["not a fact" if _g(c, "value") is None else _g(c, "value") for c in cs]
        vals = sorted(set(shown))
        obs = [o for o in act_by_key.get(k, []) if o.source == sid]
        parts = []
        for c, v in zip(cs, shown):
            note = _g(c, "note")
            parts.append("%s corrected this to %s on %s" % (_g(c, "actor"), v, _g(c, "at")[:10])
                         + ("" if note is None else " (%s)" % note))
        add("correction_conflict", k, did, vals, obs, [sid],
            "; ".join(parts) + ". Settle it: withdraw one with factpull correct --withdraw ID.", "|".join(vals))

    # status and events
    new_events = []

    def make(did, action, fp, note=None):
        e = {
            "event_id": hashlib.sha256((did + "|" + action + "|" + now).encode("utf-8")).hexdigest()[:16],
            "at": now,
            "discrepancy_id": did,
            "action": action,
            "actor": "rule:detector",
            "note": note,
            "value": None,
            "fingerprint": fp,
        }
        new_events.append(e)
        return e

    discrepancies = []
    detected = set()
    for kind, key, did, vals, oids, srcs, check, fp in found:
        detected.add(did)
        evs = list(ev_by_id.get(did, []))
        last = evs[-1] if evs else None
        action = _g(last, "action")
        if last is None:
            first_action = "accepted" if kind == "superseded" else "opened"
            evs.append(make(did, first_action, fp))
            status = "accepted" if kind == "superseded" else "open"
        elif action == "closed":
            evs.append(make(did, "reopened", fp))
            status = "open"
        elif action in ("resolved", "accepted"):
            saved = _g(last, "fingerprint")
            if saved is not None and not _fp_match(saved, fp):
                evs.append(make(did, "reopened", fp))
                status = "open"
            else:
                status = action
        else:
            status = "open"
        opened_at = None
        for e in evs:
            if _g(e, "action") in ("opened", "reopened"):
                opened_at = _g(e, "at")
        discrepancies.append(Discrepancy(did, kind, key, status, vals, oids, srcs, check, opened_at))

    notes = {}
    for k, note in closing_notes.items():
        for kd in KINDS:
            notes[discrepancy_id(kd, k)] = note
    for did, evs in ev_by_id.items():
        if _g(evs[-1], "action") in ("opened", "reopened") and did not in detected:
            make(did, "closed", None, notes.get(did, "no longer observed"))

    return Detection(claims, values, discrepancies, new_events)
