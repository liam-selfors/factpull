"""Discrepancy detector: finds where the facts recorded in the ledger disagree."""

import dataclasses
import datetime
import hashlib
import importlib.util
import os
import re
import sys
from collections import Counter
from types import SimpleNamespace

KINDS = ("unstable", "value_conflict", "superseded", "low_support", "dropped", "contradiction", "cross_source")

MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8,
    "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}

_FMT = "%Y-%m-%dT%H:%M:%SZ"
_EPOCH = "1990-01-01T00:00:00Z"
_SUBJECT_FIELD = {"attribute": "attribute", "relationship": "relation"}
_SAME_LEN = {"time": 16, "day": 10, "month": 7, "year": 4}
_DATE_LEN = {"time": 10, "day": 10, "month": 7, "year": 4}
_PAST = (("used", "to"), ("previously",), ("originally",), ("formerly",), ("no", "longer"), ("instead", "of"))
_MULTIPLIERS = {"k", "m", "mm", "b", "bn", "mn"}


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


# ---------------------------------------------------------------- loading

def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
    return os.path.dirname(d)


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


# ---------------------------------------------------------------- canonical

_MW = r"([a-z]+)\.?"
_DAY = r"(\d{1,2})(?:st|nd|rd|th)?"
_YEAR = r"(\d{4})"
_DATE_FORMS = (
    (re.compile(r"(\d{4})([-/])(\d{1,2})\2(\d{1,2})"), lambda m: (m[1], m[3], m[4])),
    (re.compile(r"(\d{4})-(\d{1,2})"), lambda m: (m[1], m[2], None)),
    (re.compile(_MW + " " + _DAY + ",? " + _YEAR), lambda m: (m[3], MONTHS.get(m[1]), m[2])),
    (re.compile(_DAY + " " + _MW + ",? " + _YEAR), lambda m: (m[3], MONTHS.get(m[2]), m[1])),
    (re.compile(_MW + ",? " + _YEAR), lambda m: (m[2], MONTHS.get(m[1]), None)),
)
_NUMBER_UNIT = re.compile(r"(-?\d+(?:\.\d+)?) ?((?:[^\W\d_]|%)+)")


def _real_date(y, m, d):
    try:
        datetime.date(y, m, d)
    except ValueError:
        return False
    return True


def canonical(text):
    for rx, parts in _DATE_FORMS:
        m = rx.fullmatch(text)
        if m:
            y, mo, d = parts(m)
            if mo is not None and _real_date(int(y), int(mo), int(d or 1)):
                if d is None:
                    return f"{y}-{int(mo):02d}"
                return f"{y}-{int(mo):02d}-{int(d):02d}"
    m = _NUMBER_UNIT.fullmatch(text)
    if m and m[2] not in _MULTIPLIERS:
        return f"{m[1]} {m[2]}"
    return text


# ---------------------------------------------------------------- said times

def _same(a, b):
    n = min(_SAME_LEN[a[1]], _SAME_LEN[b[1]])
    return a[0][:n] == b[0][:n]


def _later(a, b):
    return not _same(a, b) and a[0] > b[0]


def _date(st):
    return st[0][:_DATE_LEN[st[1]]]


def _said_after(a, b):
    """True when a (later in the ledger than b) is said last over b."""
    if (a.said is None) != (b.said is None):
        return a.said is not None
    if a.said is not None and not _same(a.said, b.said):
        return a.said[0] > b.said[0]
    return a.start >= b.start


def _word(token):
    i, j = 0, len(token)
    while i < j and not token[i].isalnum():
        i += 1
    while j > i and not token[j - 1].isalnum():
        j -= 1
    return token[i:j].casefold()


def _skippable(word):
    return not any(c.isdigit() for c in word) and word not in ("now", "to", "is")


def _occurs(words, i, target):
    acc = ""
    for w in words[i:]:
        acc += w.replace(",", "")
        if not target.startswith(acc):
            return False
        if acc == target:
            return True
    return False


def _marked_past(quote, value):
    words = [w for w in (_word(t) for t in quote.split()) if w]
    target = value.casefold().replace(" ", "").replace(",", "")
    for i in range(len(words)):
        for phrase in _PAST:
            if tuple(words[i:i + len(phrase)]) != phrase:
                continue
            j = i + len(phrase)
            for k in range(4):
                if all(_skippable(w) for w in words[j:j + k]) and _occurs(words, j + k, target):
                    return True
    return False


# ---------------------------------------------------------------- helpers

def _majority(counter):
    return min(counter, key=lambda v: (-counter[v], v))


def _latest(runs):
    return max(enumerate(runs), key=lambda t: (_g(t[1], "started_at"), t[0]))[1]


def _same_mp(runs, ref):
    mp = (_g(ref, "model"), _g(ref, "prompt_version"))
    return [r for r in runs if (_g(r, "model"), _g(r, "prompt_version")) == mp]


def _settle(evs, kind, fingerprint):
    if not evs:
        return ("accepted", "accepted") if kind == "superseded" else ("open", "opened")
    last = evs[-1]
    action = _g(last, "action")
    if action == "closed":
        return "open", "reopened"
    if action in ("resolved", "accepted"):
        last_fp = _g(last, "fingerprint")
        if last_fp is not None and last_fp != fingerprint:
            return "open", "reopened"
        return action, None
    return "open", None


def _event(did, action, now, fingerprint, note):
    return {
        "event_id": _sha16(did + "|" + action + "|" + now),
        "at": now,
        "discrepancy_id": did,
        "action": action,
        "actor": "rule:detector",
        "note": note,
        "value": None,
        "fingerprint": fingerprint,
    }


def _label(c):
    text = f'{c.entity_type} "{c.entity_name}"'
    if c.kind == "attribute":
        text += f": {c.subject} = {c.current_value}"
    elif c.kind == "relationship":
        text += f' {c.subject} "{c.target_name}"'
    return text


# ---------------------------------------------------------------- detect

def detect(ledger, current, *, now, contradictions=(), cross_source=(), judgments=None, said=None,
           repo_root="."):
    fl = _load(repo_root, "fact-ledger")
    normalize = fl.normalize
    claim_key = fl.claim_key
    judgments = judgments or {}
    said = said or {}
    runs = list(_g(ledger, "runs"))
    observations = list(_g(ledger, "observations"))
    events = list(_g(ledger, "events"))

    # Active and previous runs.
    by_source = {}
    for r in runs:
        by_source.setdefault(_g(r, "source_id"), []).append(r)
    active_by_source = {}
    previous_by_source = {}
    for src, rs in by_source.items():
        cur = [r for r in rs if current.get(src) == _g(r, "content_hash")]
        if not cur:
            continue
        active_by_source[src] = _same_mp(cur, _latest(cur))
        old = [r for r in rs if _g(r, "content_hash") != current[src]]
        if old:
            p = _latest(old)
            same_hash = [r for r in old if _g(r, "content_hash") == _g(p, "content_hash")]
            previous_by_source[src] = _same_mp(same_hash, p)
    active_runs = {_g(r, "run_id") for rs in active_by_source.values() for r in rs}
    run_by_id = {_g(r, "run_id"): r for r in runs}

    # Observation details.
    limit = (datetime.datetime.strptime(now, _FMT) + datetime.timedelta(days=1)).strftime(_FMT)
    infos = []
    for i, o in enumerate(observations):
        rid = _g(o, "run_id")
        run = run_by_id[rid]
        fact = _g(o, "fact")
        kind = _g(fact, "kind")
        src = _g(run, "source_id")
        ev = _g(fact, "evidence") or {}
        loc = _g(ev, "location") or {}
        start = _g(loc, "start")
        st = said.get(src, {}).get(_g(o, "message_id"))
        impossible = None
        if st is not None:
            st = (st[0], st[1])
            if st[0] > limit or st[0] < _EPOCH:
                impossible, st = st[0], None
        if kind == "attribute" and _marked_past(_g(ev, "quote") or "", str(_g(fact, "value"))):
            st = None
        subj = _g(o, "entity_key") or claim_key(
            {"kind": "entity", "entity_type": _g(fact, "entity_type"), "entity_name": _g(fact, "entity_name")})
        target = None
        if kind == "relationship":
            target = _g(o, "target_key") or claim_key(
                {"kind": "entity", "entity_type": _g(fact, "target_type"), "entity_name": _g(fact, "target_name")})
        infos.append(SimpleNamespace(
            idx=i, oid=_g(o, "observation_id"), key=_g(o, "claim_key"), fact=fact, kind=kind,
            run_id=rid, started=_g(run, "started_at"), source=src, active=rid in active_runs,
            value=canonical(normalize(str(_g(fact, "value")))) if kind == "attribute" else "true",
            subj=subj, target=target, said=st, impossible=impossible,
            start=-1 if start is None else start, quote=_g(ev, "quote"), conf=_g(ev, "confidence")))

    all_by_key = {}
    for x in infos:
        all_by_key.setdefault(x.key, []).append(x)
    act_by_key = {}
    for x in infos:
        if x.active:
            act_by_key.setdefault(x.key, []).append(x)
    retired = {x.target for obs in act_by_key.values() for x in obs
               if x.kind == "relationship" and normalize(_g(x.fact, "relation")) == "supersedes"}
    ev_by_id = {}
    for e in events:
        ev_by_id.setdefault(_g(e, "discrepancy_id"), []).append(e)

    def make_claim(key, f, kind, cv, support, nruns):
        seen = [x.started for x in all_by_key[key]]
        return Claim(key, kind, _g(f, "entity_type"), _g(f, "entity_name"),
                     _g(f, _SUBJECT_FIELD.get(kind, "")), _g(f, "target_name"), cv, support, nruns,
                     min(seen), max(seen))

    data = {}
    for key, obs in act_by_key.items():
        first = obs[0]
        d = SimpleNamespace(key=key, obs=obs, first=first, kind=first.kind, subj=first.subj,
                            target=first.target, dropped=False)
        sources = sorted({x.source for x in obs})
        group = [r for s in sources for r in active_by_source[s]]
        pick = [x for x in obs if x.subj not in retired] or obs
        best = {}
        for x in pick:
            b = best.get(x.run_id)
            if b is None or _said_after(x, b):
                best[x.run_id] = x
        per_src = {}
        for x in best.values():
            per_src.setdefault(x.source, []).append(x.value)
        sv = {}
        for s in sorted(per_src):
            v = _majority(Counter(per_src[s]))
            t = None
            for x in obs:
                if x.source == s and x.value == v and x.said is not None and (t is None or _later(x.said, t)):
                    t = x.said
            sv[s] = (v, t)
        dated = [(s, v, t) for s, (v, t) in sv.items() if t is not None]
        undated = [(s, v) for s, (v, t) in sv.items() if t is None]
        top = newest = None
        tied = []
        if dated:
            top = dated[0][2]
            for _, _, t in dated[1:]:
                if _later(t, top):
                    top = t
            tied = [e for e in dated if _same(e[2], top)]
            cnt = Counter()
            for s, v, _ in tied:
                cnt[v] += sum(1 for x in best.values() if x.source == s and x.value == v)
            newest = _majority(cnt)

        vc_id = discrepancy_id("value_conflict", key)
        resolved = [e for e in ev_by_id.get(vc_id, []) if _g(e, "action") == "resolved"]
        newer = None
        res = None
        if resolved:
            res = resolved[-1]
            at = _g(res, "at")
            rv = _g(res, "value")
            before = [x.said for x in all_by_key[key] if x.started <= at and x.said is not None]
            for x in obs:
                if (x.started > at and x.said is not None and x.value != rv
                        and all(_later(x.said, b) for b in before)):
                    if newer is None or not _later(newer.said, x.said):
                        newer = x

        j = judgments.get(key)
        verdict = _g(j, "verdict")
        vc = (d.kind == "attribute" and verdict not in ("same", "different") and (
            any(len(set(vs)) >= 2 for vs in per_src.values())
            or (bool(dated) and len({v for _, v, _ in tied}) >= 2)
            or (bool(dated) and any(v != newest for _, v in undated))
            or (not dated and len({v for v, _ in sv.values()}) >= 2)
            or newer is not None))
        values = sorted({x.value for x in obs})
        vc_fp = "|".join(values)
        if newer is not None:
            vc_fp += "|after " + newer.oid

        cv = None
        use_resolved = False
        if vc:
            status, _ = _settle(ev_by_id.get(vc_id, []), "value_conflict", vc_fp)
            use_resolved = status == "resolved" or newer is not None
        if use_resolved:
            cv = _g(res, "value")
        elif verdict == "same" and _g(j, "value") is not None:
            cv = canonical(normalize(_g(j, "value")))
        elif newest is not None:
            cv = newest
        else:
            svals = {v for v, _ in sv.values()}
            cv = _majority(Counter(x.value for x in best.values() if x.value in svals))

        d.claim = make_claim(key, first.fact, d.kind, cv, len({x.run_id for x in obs}), len(group))
        d.values = values
        d.vc = vc
        d.vc_fp = vc_fp
        d.newer = newer
        d.res = res
        d.dated = dated
        d.undated = undated
        d.top = top
        d.newest = newest
        data[key] = d

    # Dropped claims.
    drop = {}
    for src, prev in previous_by_source.items():
        rids = [_g(r, "run_id") for r in prev]
        common = set.intersection(*({x.key for x in infos if x.run_id == rid} for rid in rids)) - set(act_by_key)
        for x in infos:
            if x.run_id in rids and x.key in common:
                drop.setdefault(x.key, []).append(x)
    for key in sorted(drop, key=lambda k: min(x.idx for x in drop[k])):
        pobs = sorted(drop[key], key=lambda x: x.idx)
        first = pobs[0]
        d = SimpleNamespace(key=key, obs=[], pobs=pobs, first=first, kind=first.kind, subj=first.subj,
                            target=first.target, dropped=True)
        d.claim = make_claim(key, first.fact, first.kind, _majority(Counter(x.value for x in pobs)), 0,
                             len(active_by_source[first.source]))
        data[key] = d

    claims = [d.claim for d in data.values()]

    cvals = {}
    for x in infos:
        if x.key in data:
            cvals.setdefault((x.key, x.value), []).append(x)
    values = [ClaimValue(k, v, len(xs), min(x.started for x in xs), max(x.started for x in xs))
              for (k, v), xs in cvals.items()]

    # Discrepancies.
    discrepancies = []
    new_events = []
    detected = set()

    def emit(kind, ckey, did, vals, obs_list, extra_sources, check, fingerprint):
        evs = ev_by_id.get(did, [])
        status, action = _settle(evs, kind, fingerprint)
        opened_at = None
        for e in evs:
            if _g(e, "action") in ("opened", "reopened"):
                opened_at = _g(e, "at")
        if action is not None:
            new_events.append(_event(did, action, now, fingerprint, None))
            if action in ("opened", "reopened"):
                opened_at = now
        detected.add(did)
        discrepancies.append(Discrepancy(
            did, kind, ckey, status, vals, [x.oid for x in obs_list],
            sorted({x.source for x in obs_list} | extra_sources), check, opened_at))

    def unstable(d):
        return d.claim.runs >= 2 and 0 < d.claim.support < d.claim.runs

    def ent_unstable(k):
        return k in data and data[k].kind == "entity" and unstable(data[k])

    for d in data.values():
        if d.dropped:
            continue
        c = d.claim
        q = d.first.quote
        s = d.first.source
        fp = "|".join(d.values)
        if unstable(d) and not (d.kind in ("attribute", "relationship")
                                and (ent_unstable(d.subj) or ent_unstable(d.target))):
            emit("unstable", d.key, discrepancy_id("unstable", d.key), d.values, d.obs, set(),
                 f'Seen in {c.support} of {c.runs} passes. Re-read "{q}" in {s} and confirm or reject: '
                 f'{c.entity_type} "{c.entity_name}".', fp)
        if d.vc:
            if d.newer is not None:
                check = (f"You resolved this to {_g(d.res, 'value')} on {_g(d.res, 'at')[:10]}. "
                         f"A newer statement on {_date(d.newer.said)} says {d.newer.value}.")
            else:
                check = (f"Values differ: {' / '.join(d.values)}. "
                         f"Check the quoted evidence and resolve to one value.")
                for us, uv in sorted(d.undated):
                    imp = [x.impossible for x in d.obs
                           if x.source == us and x.value == uv and x.impossible is not None]
                    if imp:
                        check += f" ({us} has an impossible date {min(imp)})"
                    elif d.newest is not None and uv != d.newest:
                        check += f" ({us} has no date)"
            emit("value_conflict", d.key, discrepancy_id("value_conflict", d.key), d.values, d.obs, set(),
                 check, d.vc_fp)
        if d.kind == "relationship" and normalize(c.subject) == "supersedes":
            emit("superseded", d.key, discrepancy_id("superseded", d.key), d.values, d.obs, set(),
                 f'"{c.entity_name}" replaces "{c.target_name}". Confirm the earlier decision no longer holds.', fp)
        elif d.kind == "attribute" and not d.vc and len(d.values) >= 2:
            if len({v for _, v, _ in d.dated}) >= 2:
                others = sorted((e for e in d.dated if e[1] != c.current_value), key=lambda e: e[1])
                others.sort(key=lambda e: e[2][0], reverse=True)
                check = (f"{c.subject} changed to {c.current_value} on {_date(d.top)}; earlier "
                         + ", ".join(f"{v} on {_date(t)}" for _, v, t in others)
                         + ". Confirm the earlier value no longer holds.")
            else:
                earlier = " / ".join(v for v in d.values if v != c.current_value)
                check = (f"{c.subject} changed to {c.current_value}; earlier {earlier}. "
                         f"Confirm the earlier value no longer holds.")
            emit("superseded", d.key, discrepancy_id("superseded", d.key), d.values, d.obs, set(), check, fp)
        if not unstable(d) and len(d.obs) == 1 and d.first.conf < 0.7:
            emit("low_support", d.key, discrepancy_id("low_support", d.key), d.values, d.obs, set(),
                 f'One weak sighting (confidence {str(d.first.conf)}). Confirm "{q}" in {s}.', fp)

    dropped_entities = {k for k, d in data.items() if d.dropped and d.kind == "entity"}
    for d in data.values():
        if not d.dropped:
            continue
        if d.kind != "entity" and (d.subj in dropped_entities or d.target in dropped_entities):
            continue
        vals = sorted({x.value for x in d.pobs})
        emit("dropped", d.key, discrepancy_id("dropped", d.key), vals, d.pobs, set(),
             f"Seen in every pass of the previous version of {d.first.source} but in none of the current one. "
             f'Check whether "{d.first.quote}" was removed or missed.', "|".join(vals))

    # Contradictions.
    order = {k: i for i, k in enumerate(data)}
    seen_pairs = set()
    candidates = []
    for pair in contradictions:
        a, b = pair[0], pair[1]
        if a not in data or b not in data or a == b:
            continue
        fs = frozenset((a, b))
        if fs in seen_pairs:
            continue
        seen_pairs.add(fs)
        sa, sb = data[a].subj, data[b].subj
        if (any(x.subj == sb for x in data[a].obs) or any(x.subj == sa for x in data[b].obs)
                or sa in retired or sb in retired):
            continue
        candidates.append((a, b))
    groups = {}
    for a, b in candidates:
        g = frozenset((data[a].subj, data[b].subj))
        n = (data[a].kind == "attribute") + (data[b].kind == "attribute")
        if g not in groups or n > groups[g][0]:
            groups[g] = (n, (a, b))
    kept = {v[1] for v in groups.values()}
    for a, b in candidates:
        if (a, b) not in kept:
            continue
        first, second = sorted((a, b), key=lambda k: order[k])
        lf, ls = _label(data[first].claim), _label(data[second].claim)
        vals = sorted([lf, ls])
        obs_list = sorted(data[first].obs + data[second].obs, key=lambda x: x.idx)
        emit("contradiction", first, discrepancy_id("contradiction", first + "||" + second), vals, obs_list,
             set(), f"These claims disagree: {lf} / {ls}. Check which one holds now.", "|".join(vals))

    # Cross-source findings.
    given = set()
    for f in cross_source:
        k = _g(f, "claim_key")
        if k not in data:
            continue
        src, ent, row = _g(f, "source_id"), _g(f, "entity"), _g(f, "row")
        did = discrepancy_id("cross_source", k + "||" + src + "#" + ent + ":" + str(row))
        if did in given:
            continue
        if data[k].kind == "entity" and any(
                _g(o, "claim_key") in data and data[_g(o, "claim_key")].kind == "attribute"
                and data[_g(o, "claim_key")].subj == data[k].subj
                and (_g(o, "source_id"), _g(o, "entity"), _g(o, "row")) == (src, ent, row)
                for o in cross_source):
            continue
        given.add(did)
        label = _label(data[k].claim)
        column, value = _g(f, "column"), _g(f, "value")
        vals = sorted([label, f"{ent} row {row}: {column} = {value}"])
        emit("cross_source", k, did, vals, data[k].obs, {src},
             f'The conversations say {label}; {src} row {row} has {column} = "{value}". '
             f"Check which is right and correct the other.", "|".join(vals))

    # Closings.
    for did, evs in ev_by_id.items():
        if did not in detected and _g(evs[-1], "action") in ("opened", "reopened"):
            new_events.append(_event(did, "closed", now, None, "no longer observed"))

    return Detection(claims, values, discrepancies, new_events)
