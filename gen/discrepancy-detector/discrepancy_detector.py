"""Discrepancy detector: finds where the facts in the ledger disagree."""

import datetime as _dt
import functools
import hashlib
import importlib.util
import os
import re
import sys
from dataclasses import dataclass
from types import SimpleNamespace

VALUE_KINDS = ("value_conflict", "superseded", "low_support")
KINDS = ("unstable", "value_conflict", "superseded", "low_support", "dropped", "contradiction", "cross_source",
         "correction_conflict")

MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8,
    "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}

_MULTIPLIERS = {"k", "m", "mm", "b", "bn", "mn"}
_SUF = r"(?:st|nd|rd|th)?"
_PREC = {"time": 16, "day": 10, "month": 7, "year": 4}
_DATE = {"time": 10, "day": 10, "month": 7, "year": 4}
_PHRASES = (("used", "to"), ("previously",), ("originally",), ("formerly",), ("no", "longer"), ("instead", "of"))
_BAD_BETWEEN = ("now", "to", "is")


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


def _get(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def discrepancy_id(kind, claim_key):
    return _sha16(kind + "|" + claim_key)


# ---------------------------------------------------------------- loading

def _tool_root():
    p = os.path.dirname(os.path.abspath(__file__))
    while True:
        if os.path.basename(p) == "gen":
            return os.path.dirname(p)
        parent = os.path.dirname(p)
        if parent == p:
            return None
        p = parent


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


# ---------------------------------------------------------------- canonical values

def _ymd(y, m, d):
    try:
        return _dt.date(int(y), int(m), int(d)).isoformat()
    except ValueError:
        return None


def canonical(text):
    for pat in (r"(\d{4})-(\d{1,2})-(\d{1,2})", r"(\d{4})/(\d{1,2})/(\d{1,2})"):
        m = re.fullmatch(pat, text)
        if m:
            r = _ymd(m[1], m[2], m[3])
            if r:
                return r
    m = re.fullmatch(r"(\d{4})-(\d{1,2})", text)
    if m and _ymd(m[1], m[2], 1):
        return f"{m[1]}-{int(m[2]):02d}"
    m = re.fullmatch(r"([a-z]+)\.? (\d{1,2})" + _SUF + r",? (\d{4})", text)
    if m and m[1] in MONTHS:
        r = _ymd(m[3], MONTHS[m[1]], m[2])
        if r:
            return r
    m = re.fullmatch(r"(\d{1,2})" + _SUF + r" ([a-z]+)\.?,? (\d{4})", text)
    if m and m[2] in MONTHS:
        r = _ymd(m[3], MONTHS[m[2]], m[1])
        if r:
            return r
    m = re.fullmatch(r"([a-z]+)\.?,? (\d{4})", text)
    if m and m[1] in MONTHS:
        return f"{m[2]}-{MONTHS[m[1]]:02d}"
    m = re.fullmatch(r"(-?\d+(?:\.\d+)?) ?((?:[^\W\d_]|%)+)", text)
    if m and m[2] not in _MULTIPLIERS:
        return f"{m[1]} {m[2]}"
    return text


# ---------------------------------------------------------------- said times

def _same(a, b):
    n = min(_PREC[a[1]], _PREC[b[1]])
    return a[0][:n] == b[0][:n]


def _later(a, b):
    return not _same(a, b) and a[0] > b[0]


def _date(t):
    return t[0][:_DATE[t[1]]]


def _words(quote):
    out = []
    for raw in quote.split():
        w = re.sub(r"^[\W_]+|[\W_]+$", "", raw)
        if w:
            out.append(w.casefold())
    return out


def _marked_past(quote, value):
    words = _words(quote)
    target = value.casefold().replace(" ", "").replace(",", "")
    n = len(words)
    for i in range(n):
        for ph in _PHRASES:
            L = len(ph)
            if tuple(words[i:i + L]) != ph:
                continue
            for j in range(i + L, i + L + 4):
                between = words[i + L:j]
                if any(any(ch.isdigit() for ch in w) or w in _BAD_BETWEEN for w in between):
                    break
                acc = ""
                for k in range(j, n):
                    acc += words[k].replace(",", "")
                    if acc == target:
                        return True
                    if len(acc) >= len(target):
                        break
    return False


def _better(a, b):
    if (a.eff is None) != (b.eff is None):
        return a.eff is not None
    if a.eff is not None:
        if _later(a.eff, b.eff):
            return True
        if _later(b.eff, a.eff):
            return False
    if a.start != b.start:
        return a.start > b.start
    return a.idx > b.idx


def _said_last(lst):
    best = None
    for o in lst:
        if best is None or _better(o, best):
            best = o
    return best


def _cmp_latest(x, y):
    if _later(x[1].eff, y[1].eff):
        return -1
    if _later(y[1].eff, x[1].eff):
        return 1
    return -1 if x[0] < y[0] else 1


def _order_latest(pairs):
    return sorted(pairs, key=functools.cmp_to_key(_cmp_latest))


def _label(c):
    base = f'{c.entity_type} "{c.entity_name}"'
    if c.kind == "attribute":
        return f"{base}: {c.subject} = {c.current_value}"
    if c.kind == "relationship":
        return f'{base} {c.subject} "{c.target_name}"'
    return base


def _unstable(c):
    return c.runs >= 2 and 0 < c.support < c.runs


# ---------------------------------------------------------------- detect

def detect(ledger, current, *, now, contradictions=(), cross_source=(), judgments=None, said=None,
           names=None, closing_notes=None, disputes=(), repo_root="."):
    fl = _load_fact_ledger(repo_root)
    normalize = fl.normalize
    claim_key = fl.claim_key
    judgments = {} if judgments is None else judgments
    said = {} if said is None else said
    names = {} if names is None else names
    closing_notes = {} if closing_notes is None else closing_notes

    runs = list(_get(ledger, "runs"))
    observations = list(_get(ledger, "observations"))
    events = list(_get(ledger, "events"))
    run_by_id = {r["run_id"]: r for r in runs}

    # active runs
    latest = {}
    for r in runs:
        s = r["source_id"]
        if r.get("kind") != "correction" and s in current and r["content_hash"] == current[s]:
            if s not in latest or r["started_at"] >= latest[s]["started_at"]:
                latest[s] = r
    active = set()
    passes = {}
    for r in runs:
        s = r["source_id"]
        if s not in current or r["content_hash"] != current[s]:
            continue
        if r.get("kind") == "correction":
            active.add(r["run_id"])
        elif (r["model"], r["prompt_version"]) == (latest[s]["model"], latest[s]["prompt_version"]):
            active.add(r["run_id"])
            passes.setdefault(s, []).append(r["run_id"])
    active_sources = {run_by_id[rid]["source_id"] for rid in active}

    now_plus = (_dt.datetime.strptime(now, "%Y-%m-%dT%H:%M:%SZ") + _dt.timedelta(days=1)).strftime(
        "%Y-%m-%dT%H:%M:%SZ")

    def value_of(fact):
        if fact.get("kind") == "attribute":
            return canonical(normalize(str(fact.get("value"))))
        return "true"

    def entity_key(etype, ename):
        return claim_key({"kind": "entity", "entity_type": etype, "entity_name": ename})

    infos = []
    for i, obs in enumerate(observations):
        run = run_by_id[obs["run_id"]]
        fact = obs["fact"]
        src = run["source_id"]
        ev = fact.get("evidence") or {}
        loc = ev.get("location") or {}
        start = loc.get("start")
        value = value_of(fact)
        quote = ev.get("quote") or ""
        entry = said.get(src, {}).get(obs.get("message_id"))
        raw = None
        speaker = None
        impossible = False
        time = None
        if entry is not None:
            time = entry[0]
            if len(entry) > 2 and isinstance(entry[2], str) and entry[2]:
                speaker = entry[2]
            if entry[0] > now_plus or entry[0] < "1990-01-01T00:00:00Z":
                impossible = True
            else:
                raw = (entry[0], entry[1])
        past = fact.get("kind") == "attribute" and _marked_past(quote, value)
        tgt = None
        if fact.get("kind") == "relationship":
            tgt = obs.get("target_key") or entity_key(fact.get("target_type"), fact.get("target_name"))
        infos.append(SimpleNamespace(
            idx=i, obs=obs, id=obs["observation_id"], ck=obs["claim_key"], fact=fact,
            run_id=obs["run_id"], source=src, started=run["started_at"], value=value,
            subj=obs.get("entity_key") or entity_key(fact.get("entity_type"), fact.get("entity_name")),
            tgt=tgt, raw=raw, eff=None if past else raw, speaker=speaker, impossible=impossible,
            time=time, past=past, start=-1 if start is None else start, quote=quote,
            conf=ev.get("confidence"), active=obs["run_id"] in active,
        ))

    by_key = {}
    all_by_key = {}
    for o in infos:
        all_by_key.setdefault(o.ck, []).append(o)
        if o.active:
            by_key.setdefault(o.ck, []).append(o)

    retired = set()
    for k, lst in by_key.items():
        f = lst[0].fact
        if f.get("kind") == "relationship" and f.get("relation") == "supersedes":
            retired.update(o.tgt for o in lst)

    ev_by = {}
    for e in events:
        ev_by.setdefault(e["discrepancy_id"], []).append(e)

    def last_action(did):
        evs = ev_by.get(did)
        return evs[-1]["action"] if evs else None

    def latest_resolved(ids):
        best = None
        for e in events:
            if e["discrepancy_id"] in ids and e["action"] == "resolved" and e.get("value") is not None:
                best = e
        return best

    def newer(k, lst, res):
        at = res["at"]
        rv = res["value"]
        before = [o.eff for o in all_by_key[k] if o.started <= at and o.eff is not None]
        best = None
        for o in lst:
            if o.started > at and o.eff is not None and o.value != rv and all(_later(o.eff, b) for b in before):
                if best is None or not _later(best.eff, o.eff):
                    best = o
        return best

    def subject_of(f):
        kind = f.get("kind")
        if kind == "attribute":
            return f.get("attribute")
        if kind == "relationship":
            return f.get("relation")
        return None

    claims = []
    cinfo = {}
    for k, lst in by_key.items():
        first = lst[0]
        f = first.fact
        kind = f.get("kind")
        sources = sorted({o.source for o in lst})
        group = [rid for s in sources for rid in passes.get(s, [])]
        support = len({o.run_id for o in lst})
        seen = [o.started for o in all_by_key[k]]
        entered = sum(1 for o in lst if o.obs.get("entered_by") is not None)

        use = [o for o in lst if o.subj not in retired] or lst
        by_run = {}
        for o in use:
            by_run.setdefault(o.run_id, []).append(o)
        standing = {rid: _said_last(ol).value for rid, ol in by_run.items()}

        sv = {}
        for s in sources:
            if not passes.get(s):
                continue
            counts = {}
            for rid, v in standing.items():
                if run_by_id[rid]["source_id"] == s:
                    counts[v] = counts.get(v, 0) + 1
            if counts:
                v = min(counts, key=lambda x: (-counts[x], x))
                t = None
                for o in lst:
                    if o.source == s and o.value == v and o.eff is not None and (t is None or _later(o.eff, t)):
                        t = o.eff
                sv[s] = (v, t)

        dated = {s: vt for s, vt in sv.items() if vt[1] is not None}
        newest = None
        tied = []
        if dated:
            lt = None
            for s in sorted(dated):
                if lt is None or _later(dated[s][1], lt):
                    lt = dated[s][1]
            tied = [s for s in sorted(dated) if _same(dated[s][1], lt)]
            cnt = {}
            for s in tied:
                v = dated[s][0]
                cnt[v] = cnt.get(v, 0) + sum(
                    1 for rid, x in standing.items() if run_by_id[rid]["source_id"] == s and x == v)
            newest = min(cnt, key=lambda x: (-cnt[x], x))

        j = judgments.get(k)
        verdict = _get(j, "verdict")
        rival = False
        reopen = None
        res = None
        vc = False
        if kind == "attribute":
            per_src = {}
            for rid, v in standing.items():
                per_src.setdefault(run_by_id[rid]["source_id"], set()).add(v)
            c_a = any(len(x) >= 2 for x in per_src.values())
            c_b = bool(dated) and len({dated[s][0] for s in tied}) >= 2
            c_c = bool(dated) and any(t is None and v != newest for v, t in sv.values())
            nsp = {o.speaker for o in lst if o.eff is not None and o.value == newest and o.speaker is not None}
            rival = bool(dated) and any(
                o.eff is not None and o.subj not in retired and o.value != newest
                and (o.speaker is None or o.speaker not in nsp) for o in lst)
            c_e = not dated and len({v for v, t in sv.values()}) >= 2
            exempt = verdict in ("same", "different")
            vc_id = discrepancy_id("value_conflict", k)
            r0_ids = {discrepancy_id(x, k) for x in VALUE_KINDS if last_action(discrepancy_id(x, k)) == "resolved"}
            whole = latest_resolved(r0_ids | {vc_id})
            if whole is not None and not exempt:
                reopen = newer(k, lst, whole)
            res = whole if reopen is not None else latest_resolved(r0_ids)
            vc = not exempt and (c_a or c_b or c_c or rival or c_e or reopen is not None)

        if res is not None:
            cv = res["value"]
        elif verdict == "same" and _get(j, "value") is not None:
            cv = canonical(normalize(_get(j, "value")))
        elif newest is not None:
            cv = newest
        else:
            cnt = {}
            for v, t in sv.values():
                cnt[v] = sum(1 for rid in group if standing.get(rid) == v)
            cv = min(cnt, key=lambda x: (-cnt[x], x), default=None)

        claim = Claim(k, kind, f.get("entity_type"), f.get("entity_name"), subject_of(f), f.get("target_name"),
                      cv, support, len(group), min(seen), max(seen), entered)
        claims.append(claim)
        cinfo[k] = SimpleNamespace(claim=claim, obs=lst, subj=first.subj, tgt=first.tgt, newest=newest, sv=sv,
                                   rival=rival, reopen=reopen, res=res, vc=vc)

    # dropped claims
    dropped = {}
    for s in current:
        if s not in active_sources:
            continue
        older = [r for r in runs if r["source_id"] == s and r["content_hash"] != current[s]
                 and r.get("kind") != "correction"]
        if not older:
            continue
        named = None
        for r in older:
            if named is None or r["started_at"] >= named["started_at"]:
                named = r
        prev = {r["run_id"] for r in older if r["content_hash"] == named["content_hash"]
                and r["model"] == named["model"] and r["prompt_version"] == named["prompt_version"]}
        seen_by = {}
        for o in infos:
            if o.run_id in prev:
                seen_by.setdefault(o.ck, []).append(o)
        for key, ol in seen_by.items():
            if key not in by_key and {o.run_id for o in ol} == prev:
                dropped.setdefault(key, []).extend(ol)

    dropped_order = sorted(dropped, key=lambda kk: min(o.idx for o in dropped[kk]))
    for key in dropped_order:
        ol = sorted(dropped[key], key=lambda o: o.idx)
        dropped[key] = ol
        first = ol[0]
        f = first.fact
        cnt = {}
        for o in ol:
            cnt[o.value] = cnt.get(o.value, 0) + 1
        seen = [o.started for o in all_by_key[key]]
        claim = Claim(key, f.get("kind"), f.get("entity_type"), f.get("entity_name"), subject_of(f),
                      f.get("target_name"), min(cnt, key=lambda x: (-cnt[x], x)), 0,
                      len(passes.get(first.source, [])), min(seen), max(seen), 0)
        claims.append(claim)
        cinfo[key] = SimpleNamespace(claim=claim, obs=[], subj=first.subj, tgt=first.tgt)

    # values
    keyset = set(cinfo)
    cvals = {}
    for o in infos:
        if o.ck in keyset:
            item = cvals.get((o.ck, o.value))
            if item is None:
                cvals[(o.ck, o.value)] = ClaimValue(o.ck, o.value, 1, o.started, o.started)
            else:
                item.observations += 1
                item.first_seen = min(item.first_seen, o.started)
                item.last_seen = max(item.last_seen, o.started)

    # discrepancies
    found = []

    def add(kind, ck, vals, ids, srcs, check, fp=None, did=None):
        found.append((did or discrepancy_id(kind, ck), kind, ck, vals, ids, srcs, check,
                      "|".join(vals) if fp is None else fp))

    def echo(key):
        return key in cinfo and cinfo[key].claim.kind == "entity" and _unstable(cinfo[key].claim)

    def speaker_label(o):
        return names.get(o.speaker, o.speaker) if o.speaker is not None else o.source

    pos = {c.claim_key: n for n, c in enumerate(claims)}

    for c in claims:
        k = c.claim_key
        if k in dropped:
            continue
        ci = cinfo[k]
        lst = ci.obs
        vals = sorted({o.value for o in lst})
        ids = [o.id for o in lst]
        srcs = sorted({o.source for o in lst})
        q = lst[0].quote
        s0 = lst[0].source
        if _unstable(c) and not (c.kind != "entity" and (echo(ci.subj) or echo(ci.tgt))):
            add("unstable", k, vals, ids, srcs,
                f'Seen in {c.support} of {c.runs} passes. Re-read "{q}" in {s0} and confirm or reject: '
                f'{c.entity_type} "{c.entity_name}".')
        dated_obs = [o for o in lst if o.eff is not None and o.subj not in retired]
        if ci.vc:
            fp = None
            if ci.reopen is not None:
                fp = "|".join(vals) + "|after " + ci.reopen.id
                check = (f"You resolved this to {ci.res['value']} on {ci.res['at'][:10]}. A newer statement on "
                         f"{_date(ci.reopen.eff)} says {ci.reopen.value}.")
            elif ci.rival:
                best = {}
                for o in dated_obs:
                    b = best.get(o.value)
                    if b is None or _later(o.eff, b.eff) or (_same(o.eff, b.eff) and o.source < b.source):
                        best[o.value] = o
                entries = " and ".join(f"{v} ({o.source}, {_date(o.eff)})"
                                       for v, o in _order_latest(best.items()))
                check = (f"Different speakers give different values: {entries}. Showing the newest. It may have "
                         f"changed, one may be wrong, or they may be about different things.")
            else:
                check = (f"Values differ: {' / '.join(vals)}. Check the quoted evidence and resolve to one "
                         f"value.")
                for s in sorted(ci.sv):
                    v, t = ci.sv[s]
                    if t is not None:
                        continue
                    obs_sv = [o for o in lst if o.source == s and o.value == v]
                    imp = [o.time for o in obs_sv if o.impossible]
                    if imp:
                        check += f" ({s} has an impossible date {min(imp)})"
                    elif ci.newest is not None and v != ci.newest:
                        if all(o.raw is not None and o.past for o in obs_sv):
                            check += f" ({s} gives it as a past figure)"
                        else:
                            check += f" ({s} has no date)"
            add("value_conflict", k, vals, ids, srcs, check, fp=fp)
        if (c.kind == "relationship" and c.subject == "supersedes") or (
                c.kind == "attribute" and not ci.vc and len(vals) >= 2):
            if c.kind == "relationship":
                check = f'"{c.entity_name}" replaces "{c.target_name}". Confirm the earlier decision no longer holds.'
            else:
                dvals = {o.value for o in dated_obs}
                if len(dvals) >= 2 and ci.newest in dvals:
                    last = {v: _said_last([o for o in dated_obs if o.value == v]) for v in dvals}
                    top = last[ci.newest]
                    others = _order_latest([(v, o) for v, o in last.items() if v != ci.newest])
                    check = (f"{speaker_label(top)} gave {ci.newest} on {_date(top.eff)}, after "
                             + ", ".join(f"{v} on {_date(o.eff)}" for v, o in others)
                             + ". Confirm the earlier value no longer holds.")
                else:
                    others = [v for v in vals if v != c.current_value]
                    check = (f"{c.subject} was given as {c.current_value}, after {' / '.join(others)}. "
                             f"Confirm the earlier value no longer holds.")
            add("superseded", k, vals, ids, srcs, check)
        if not _unstable(c) and len(lst) == 1 and lst[0].conf < 0.7:
            add("low_support", k, vals, ids, srcs,
                f'One weak sighting (confidence {str(lst[0].conf)}). Confirm "{q}" in {s0}.')

    def dropped_entity(key):
        return key in dropped and cinfo[key].claim.kind == "entity"

    for key in dropped_order:
        di = cinfo[key]
        if di.claim.kind != "entity" and (dropped_entity(di.subj) or dropped_entity(di.tgt)):
            continue
        ol = dropped[key]
        add("dropped", key, sorted({o.value for o in ol}), [o.id for o in ol], sorted({o.source for o in ol}),
            f"Seen in every pass of the previous version of {ol[0].source} but in none of the current one. "
            f'Check whether "{ol[0].quote}" was removed or missed.')

    # contradictions
    seen_pairs = set()
    groups = {}
    for n, pair in enumerate(contradictions):
        a, b = pair
        if a not in cinfo or b not in cinfo or a == b:
            continue
        A, B = cinfo[a], cinfo[b]
        if any(o.subj == B.subj for o in A.obs) or any(o.subj == A.subj for o in B.obs):
            continue
        if A.subj in retired or B.subj in retired:
            continue
        un = frozenset((a, b))
        if un in seen_pairs:
            continue
        seen_pairs.add(un)
        g = frozenset((A.subj, B.subj))
        na = (A.claim.kind == "attribute") + (B.claim.kind == "attribute")
        if g not in groups or na > groups[g][2]:
            groups[g] = (n, (a, b), na)
    for n, (a, b), na in sorted(groups.values()):
        first, second = sorted((a, b), key=pos.get)
        F, S = cinfo[first], cinfo[second]
        both = sorted(F.obs + S.obs, key=lambda o: o.idx)
        lf, ls = _label(F.claim), _label(S.claim)
        add("contradiction", first, sorted([lf, ls]), [o.id for o in both], sorted({o.source for o in both}),
            f"These claims disagree: {lf} / {ls}. Check which one holds now.",
            did=discrepancy_id("contradiction", first + "||" + second))

    # cross-source findings
    given = set()
    for fnd in cross_source:
        ck = fnd["claim_key"]
        if ck not in cinfo:
            continue
        ci = cinfo[ck]
        if ci.claim.kind == "entity" and any(
                g["claim_key"] in cinfo and cinfo[g["claim_key"]].claim.kind == "attribute"
                and cinfo[g["claim_key"]].subj == ci.subj and g["source_id"] == fnd["source_id"]
                and g["entity"] == fnd["entity"] and g["row"] == fnd["row"] for g in cross_source):
            continue
        did = discrepancy_id("cross_source",
                             ck + "||" + fnd["source_id"] + "#" + fnd["entity"] + ":" + str(fnd["row"]))
        if did in given:
            continue
        given.add(did)
        label = _label(ci.claim)
        row_text = f"{fnd['entity']} row {fnd['row']}: {fnd['column']} = {fnd['value']}"
        add("cross_source", ck, sorted([label, row_text]), [o.id for o in ci.obs],
            sorted({o.source for o in ci.obs} | {fnd["source_id"]}),
            f'The conversations say {label}; {fnd["source_id"]} row {fnd["row"]} has {fnd["column"]} = '
            f'"{fnd["value"]}". Check which is right and correct the other.',
            did=did)

    # correction disputes
    for dsp in disputes:
        ck = dsp["claim_key"]
        src = dsp["source_id"]
        corr = dsp["corrections"]
        parts = []
        for x in corr:
            v = "not a fact" if x["value"] is None else x["value"]
            note = "" if x["note"] is None else f" ({x['note']})"
            parts.append(f"{x['actor']} corrected this to {v} on {x['at'][:10]}{note}")
        obs = [o for o in by_key.get(ck, []) if o.source == src]
        add("correction_conflict", ck,
            sorted({"not a fact" if x["value"] is None else x["value"] for x in corr}),
            [o.id for o in obs], [src],
            "; ".join(parts) + ". Settle it: withdraw one with factpull correct --withdraw ID.",
            did=discrepancy_id("correction_conflict", ck + "||" + "|".join(x["correction_id"] for x in corr)))

    # status and events
    new_events = []

    def make(did, action, fp, note=None):
        e = {"event_id": _sha16(did + "|" + action + "|" + now), "at": now, "discrepancy_id": did,
             "action": action, "actor": "rule:detector", "note": note, "value": None, "fingerprint": fp}
        new_events.append(e)
        return e

    discrepancies = []
    detected = set()
    for did, kind, ck, vals, ids, srcs, check, fp in found:
        detected.add(did)
        evs = ev_by.get(did, [])
        new = None
        if not evs:
            action = "accepted" if kind == "superseded" else "opened"
            new = make(did, action, fp)
            status = "accepted" if action == "accepted" else "open"
        elif evs[-1]["action"] == "closed":
            new = make(did, "reopened", fp)
            status = "open"
        elif evs[-1]["action"] in ("resolved", "accepted"):
            last_fp = evs[-1].get("fingerprint")
            if last_fp is not None and last_fp != fp:
                new = make(did, "reopened", fp)
                status = "open"
            else:
                status = evs[-1]["action"]
        else:
            status = "open"
        opened_at = None
        for e in evs + ([new] if new is not None else []):
            if e["action"] in ("opened", "reopened"):
                opened_at = e["at"]
        discrepancies.append(Discrepancy(did, kind, ck, status, vals, ids, srcs, check, opened_at))

    key_of = {}
    for ck in all_by_key:
        for kd in KINDS:
            key_of.setdefault(discrepancy_id(kd, ck), ck)
    for did, evs in ev_by.items():
        if evs[-1]["action"] in ("opened", "reopened") and did not in detected:
            make(did, "closed", None, closing_notes.get(key_of.get(did), "no longer observed"))

    return Detection(claims, list(cvals.values()), discrepancies, new_events)
