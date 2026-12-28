"""Discrepancy Detector: finds where the facts in the ledger disagree."""

import dataclasses
import datetime
import functools
import hashlib
import importlib.util
import os
import re
import sys

VALUE_KINDS = ("value_conflict", "superseded", "low_support")
KINDS = ("unstable", "value_conflict", "superseded", "low_support", "dropped", "contradiction", "cross_source",
         "correction_conflict")

MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8,
    "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}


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
    first_seen: object
    last_seen: object
    entered: int = 0


@dataclasses.dataclass(eq=True)
class ClaimValue:
    claim_key: str
    value: str
    observations: int
    first_seen: object
    last_seen: object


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


@dataclasses.dataclass(eq=True)
class Detection:
    claims: list
    values: list
    discrepancies: list
    new_events: list


# ---------------------------------------------------------------- helpers

def _get(obj, key):
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def discrepancy_id(kind, claim_key):
    return _sha16(kind + "|" + claim_key)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen":
        parent = os.path.dirname(d)
        if parent == d:
            return d
        d = parent
    return os.path.dirname(d)


def _load(repo_root, slug):
    name = slug.replace("-", "_")
    d = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(d):
        d = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(d, name + ".py")
    real = os.path.realpath(path)
    mod = sys.modules.get(name)
    if mod is not None and getattr(mod, "__file__", None) and os.path.realpath(mod.__file__) == real:
        return mod
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def active_runs(runs, current):
    latest = {}
    for r in runs:
        s = r["source_id"]
        if r.get("kind") != "correction" and s in current and current[s] == r["content_hash"]:
            if s not in latest or r["started_at"] >= latest[s]["started_at"]:
                latest[s] = r
    out = set()
    for r in runs:
        s = r["source_id"]
        if s not in current or current[s] != r["content_hash"]:
            continue
        if r.get("kind") == "correction" or _mp(r) == _mp(latest[s]):
            out.add(r["run_id"])
    return out


def _mp(r):
    return (r.get("model"), r.get("prompt_version"))


# ---------------------------------------------------------------- canonical

_LETTERS = r"[^\W\d_]+"
_GROUPED = r"-?[1-9]\d{0,2}(?:,\d{3})+(?:\.\d+)?"
_DATE1 = re.compile(r"(\d{4})([-/])(\d{1,2})\2(\d{1,2})")
_DATE2 = re.compile(r"(\d{4})-(\d{1,2})")
_MDY = re.compile(r"(" + _LETTERS + r")\.? (\d{1,2})(?:st|nd|rd|th)?,? (\d{4})")
_DMY = re.compile(r"(\d{1,2})(?:st|nd|rd|th)? (" + _LETTERS + r")\.?,? (\d{4})")
_MY = re.compile(r"(" + _LETTERS + r")\.?,? (\d{4})")
_UNIT = re.compile(r"(" + _GROUPED + r"|-?\d+(?:\.\d+)?) ?((?:[^\W\d_]|%)+)")
_MONEY = re.compile(r"([$€£]?)(" + _GROUPED + r")")
_MULTIPLIERS = ("k", "m", "mm", "b", "bn", "mn")


def _ymd(y, m, d):
    try:
        datetime.date(int(y), int(m), int(d))
    except ValueError:
        return None
    return "%04d-%02d-%02d" % (int(y), int(m), int(d))


def canonical(text):
    m = _DATE1.fullmatch(text)
    if m:
        r = _ymd(m[1], m[3], m[4])
        if r:
            return r
    m = _DATE2.fullmatch(text)
    if m:
        r = _ymd(m[1], m[2], 1)
        if r:
            return r[:7]
    m = _MDY.fullmatch(text)
    if m and m[1] in MONTHS:
        r = _ymd(m[3], MONTHS[m[1]], m[2])
        if r:
            return r
    m = _DMY.fullmatch(text)
    if m and m[2] in MONTHS:
        r = _ymd(m[3], MONTHS[m[2]], m[1])
        if r:
            return r
    m = _MY.fullmatch(text)
    if m and m[1] in MONTHS:
        return "%s-%02d" % (m[2], MONTHS[m[1]])
    m = _UNIT.fullmatch(text)
    if m and m[2] not in _MULTIPLIERS:
        return m[1].replace(",", "") + " " + m[2]
    m = _MONEY.fullmatch(text)
    if m:
        return m[1] + m[2].replace(",", "")
    return text


def _fp_match(saved, cur):
    parts = saved.split("|")
    tail = []
    if parts[-1].startswith("after "):
        tail = [parts.pop()]
    return "|".join(sorted({canonical(p) for p in parts}) + tail) == cur


# ---------------------------------------------------------------- said times

_PREC_LEN = {"time": 16, "day": 10, "month": 7, "year": 4}
_DATE_LEN = {"time": 10, "day": 10, "month": 7, "year": 4}


def _same(a, b):
    n = min(_PREC_LEN[a[1]], _PREC_LEN[b[1]])
    return a[0][:n] == b[0][:n]


def _later(a, b):
    return not _same(a, b) and a[0] > b[0]


def _date(st):
    return st[0][:_DATE_LEN[st[1]]]


def _latest(times):
    best = None
    for t in times:
        if best is None or _later(t, best):
            best = t
    return best


_PAST = (("used", "to"), ("previously",), ("originally",), ("formerly",), ("no", "longer"), ("instead", "of"))


def _word(tok):
    i, j = 0, len(tok)
    while i < j and not tok[i].isalnum():
        i += 1
    while j > i and not tok[j - 1].isalnum():
        j -= 1
    return tok[i:j].casefold()


def _stop(word):
    return word in ("now", "to", "is") or any(c.isdigit() for c in word)


def _occurs(words, s, target):
    acc = ""
    for w in words[s:]:
        acc += w.replace(",", "")
        if acc == target:
            return True
        if len(acc) >= len(target):
            return False
    return False


def _marked_past(quote, value):
    target = value.casefold().replace(" ", "").replace(",", "")
    words = [_word(t) for t in (quote or "").split()]
    n = len(words)
    for i in range(n):
        for ph in _PAST:
            if tuple(words[i:i + len(ph)]) != ph:
                continue
            j = i + len(ph)
            for k in range(4):
                s = j + k
                if s >= n:
                    break
                if k and _stop(words[s - 1]):
                    break
                if _occurs(words, s, target):
                    return True
    return False


class _O:
    pass


def _said_cmp(a, b):
    if (a.st is None) != (b.st is None):
        return 1 if a.st is not None else -1
    if a.st is not None:
        if _later(a.st, b.st):
            return 1
        if _later(b.st, a.st):
            return -1
    return (a.start > b.start) - (a.start < b.start)


def _said_last(obs):
    best = None
    for o in obs:
        if best is None or _said_cmp(o, best) >= 0:
            best = o
    return best


def _rep_by_source(obs):
    best = None
    for o in obs:
        if best is None or _later(o.st, best.st):
            best = o
            continue
        if _later(best.st, o.st):
            continue
        if o.src < best.src or (o.src == best.src and o.start >= best.start):
            best = o
    return best


def _by_time_desc(reps):
    def cmp(a, b):
        if _later(reps[a].st, reps[b].st):
            return -1
        if _later(reps[b].st, reps[a].st):
            return 1
        return (a > b) - (a < b)
    return sorted(reps, key=functools.cmp_to_key(cmp))


def _most(vals):
    return min(set(vals), key=lambda v: (-vals.count(v), v))


def _label(c):
    s = '%s "%s"' % (c.entity_type, c.entity_name)
    if c.kind == "attribute":
        s += ": %s = %s" % (c.subject, c.current_value)
    elif c.kind == "relationship":
        s += ' %s "%s"' % (c.subject, c.target_name)
    return s


def _ucond(c):
    return c.runs >= 2 and c.entered == 0 and 0 < c.support < c.runs


# ---------------------------------------------------------------- detect

def detect(ledger, current, *, now, contradictions=(), cross_source=(), judgments=None, said=None, names=None,
           closing_notes=None, disputes=(), repo_root="."):
    fl = _load(repo_root, "fact-ledger")
    norm = fl.normalize
    ckey = fl.claim_key
    judgments = judgments or {}
    said = said or {}
    names = names or {}
    closing_notes = closing_notes or {}

    runs = list(_get(ledger, "runs"))
    observations = list(_get(ledger, "observations"))
    events = list(_get(ledger, "events"))
    run_by = {r["run_id"]: r for r in runs}
    active = active_runs(runs, current)
    limit = (datetime.datetime.strptime(now, "%Y-%m-%dT%H:%M:%SZ")
             + datetime.timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")

    infos = []
    for idx, ob in enumerate(observations):
        o = _O()
        o.idx = idx
        o.ob = ob
        o.id = ob["observation_id"]
        o.ck = ob["claim_key"]
        fact = ob["fact"]
        o.fact = fact
        o.run = run_by[ob["run_id"]]
        o.src = o.run["source_id"]
        o.active = ob["run_id"] in active
        o.kind = fact.get("kind")
        if o.kind == "attribute":
            raw = norm(str(fact.get("value")))
            o.value = canonical(raw)
        else:
            raw = "true"
            o.value = "true"
        o.subj = ob.get("entity_key") or ckey(
            {"kind": "entity", "entity_type": fact.get("entity_type"), "entity_name": fact.get("entity_name")})
        o.targ = None
        if o.kind == "relationship":
            o.targ = ob.get("target_key") or ckey(
                {"kind": "entity", "entity_type": fact.get("target_type"), "entity_name": fact.get("target_name")})
        ev = fact.get("evidence") or {}
        o.quote = ev.get("quote")
        o.conf = ev.get("confidence")
        loc = ev.get("location") or {}
        start = loc.get("start")
        o.start = -1 if start is None else start
        entry = (said.get(o.src) or {}).get(ob.get("message_id"))
        o.possible = None
        o.impossible = None
        o.speaker = None
        if entry is not None:
            if len(entry) > 2 and isinstance(entry[2], str) and entry[2]:
                o.speaker = entry[2]
            if entry[0] > limit or entry[0] < "1990-01-01T00:00:00Z":
                o.impossible = entry[0]
            else:
                o.possible = (entry[0], entry[1])
        o.past = o.kind == "attribute" and _marked_past(o.quote, raw)
        o.st = None if o.past else o.possible
        o.label = names.get(o.speaker, o.speaker) if o.speaker is not None else o.src
        infos.append(o)

    by_all = {}
    for o in infos:
        by_all.setdefault(o.ck, []).append(o)
    by_act = {}
    for o in infos:
        if o.active:
            by_act.setdefault(o.ck, []).append(o)
    act_obs = [o for o in infos if o.active]
    retired = {o.targ for o in act_obs
               if o.kind == "relationship" and norm(o.fact.get("relation")) == "supersedes"}

    act_by_src = {}
    for r in runs:
        if r["run_id"] in active:
            act_by_src.setdefault(r["source_id"], []).append(r)

    ev_by_id = {}
    for e in events:
        ev_by_id.setdefault(e["discrepancy_id"], []).append(e)

    def resolution(ids):
        res = None
        for e in events:
            if e["discrepancy_id"] in ids and e.get("action") == "resolved" and e.get("value") is not None:
                res = e
        return res

    def reopener(ck, obs, res):
        at = res["at"]
        rv = canonical(norm(str(res["value"])))
        prior = [p.st for p in by_all[ck] if p.run["started_at"] <= at and p.st is not None]
        best = None
        for o in obs:
            if (o.run["started_at"] > at and o.st is not None and o.value != rv
                    and all(_later(o.st, p) for p in prior)):
                if best is None or not _later(best.st, o.st):
                    best = o
        return best

    recs = {}
    order = []
    for ck, obs in by_act.items():
        rec = {"obs": obs, "subj": obs[0].subj, "targ": obs[0].targ, "dropped": False}
        fact = obs[0].fact
        kind = fact.get("kind")
        if kind == "attribute":
            subject = fact.get("attribute")
        elif kind == "relationship":
            subject = fact.get("relation")
        else:
            subject = None
        srcs = {o.src for o in obs}
        group = [r for r in runs
                 if r["run_id"] in active and r["source_id"] in srcs and r.get("kind") != "correction"]
        support = len({o.run["run_id"] for o in obs})
        entered = sum(1 for o in obs if o.ob.get("entered_by"))
        seen = [o.run["started_at"] for o in by_all[ck]]

        per_run = {}
        for o in obs:
            per_run.setdefault(o.run["run_id"], []).append(o)
        basis = {rid: [o for o in lst if o.subj not in retired] for rid, lst in per_run.items()}
        basis = {rid: lst for rid, lst in basis.items() if lst} or per_run
        standing = {rid: _said_last(lst).value for rid, lst in basis.items()}

        src_runs = {}
        for s in sorted({r["source_id"] for r in group}):
            src_runs[s] = [standing[r["run_id"]] for r in act_by_src[s] if r["run_id"] in standing]
        src_vals = {}
        for s, vals in src_runs.items():
            if vals:
                v = _most(vals)
                src_vals[s] = (v, _latest([o.st for o in obs if o.src == s and o.value == v and o.st is not None]))

        dated = {s: sv for s, sv in src_vals.items() if sv[1] is not None}
        newest = None
        tied_conflict = False
        if dated:
            newest_t = _latest([t for _, t in dated.values()])
            tied = [s for s, (v, t) in dated.items() if _same(t, newest_t)]
            tvals = {dated[s][0] for s in tied}
            if len(tvals) > 1:
                tied_conflict = True
                cnt = [v for s in tied for v in src_runs[s]]
                newest = min(tvals, key=lambda v: (-cnt.count(v), v))
            else:
                newest = tvals.pop()

        j = judgments.get(ck)
        verdict = _get(j, "verdict")
        judged = verdict in ("same", "different")

        res = None
        ro = None
        if kind == "attribute":
            vk_ids = {discrepancy_id(k, ck) for k in VALUE_KINDS}
            last_res = {i for i in vk_ids if ev_by_id.get(i) and ev_by_id[i][-1].get("action") == "resolved"}
            r1 = resolution(last_res)
            cand = resolution(last_res | {discrepancy_id("value_conflict", ck)})
            if cand is not None and not judged:
                ro = reopener(ck, obs, cand)
                if ro is not None:
                    res = cand
            if res is None:
                res = r1
                if r1 is not None and not judged:
                    ro = reopener(ck, obs, r1)

        if res is not None:
            cv = res["value"]
        elif verdict == "same" and _get(j, "value") is not None:
            cv = canonical(norm(str(_get(j, "value"))))
        elif newest is not None:
            cv = newest
        else:
            cands = {v for v, _ in src_vals.values()}
            gv = [standing[r["run_id"]] for r in group if r["run_id"] in standing]
            cv = min(cands, key=lambda v: (-gv.count(v), v)) if cands else None

        claim = Claim(ck, kind, fact.get("entity_type"), fact.get("entity_name"), subject,
                      fact.get("target_name"), cv, support, len(group), min(seen), max(seen), entered)

        cand_obs = [o for o in obs if o.st is not None and o.subj not in retired]
        rival = False
        if newest is not None:
            newest_speakers = {p.speaker for p in obs if p.st is not None and p.value == newest}
            rival = any(o.value != newest and (o.speaker is None or o.speaker not in newest_speakers)
                        for o in cand_obs)
        multi_src = any(len(set(vals)) >= 2 for vals in src_runs.values())
        undated_diff = bool(dated) and any(t is None and v != newest for v, t in src_vals.values())
        nodated_multi = not dated and len({v for v, _ in src_vals.values()}) >= 2

        rec.update(claim=claim, src_vals=src_vals, newest=newest, res=res, ro=ro, rival=rival,
                   cand_obs=cand_obs,
                   vc=(kind == "attribute" and not judged
                       and (multi_src or tied_conflict or undated_diff or rival or nodated_multi
                            or ro is not None)))
        recs[ck] = rec
        order.append(ck)

    # dropped claims
    active_cks = set(by_act)
    dropped_found = {}
    for s in current:
        if s not in act_by_src:
            continue
        old = None
        for r in runs:
            if r["source_id"] == s and r["content_hash"] != current[s] and (
                    old is None or r["started_at"] >= old["started_at"]):
                old = r
        if old is None:
            continue
        prev_ids = {r["run_id"] for r in runs
                    if r["source_id"] == s and r["content_hash"] == old["content_hash"] and _mp(r) == _mp(old)}
        pobs = {}
        for o in infos:
            if o.ob["run_id"] in prev_ids:
                pobs.setdefault(o.ck, []).append(o)
        for ck, lst in pobs.items():
            if ck in active_cks or {o.ob["run_id"] for o in lst} != prev_ids:
                continue
            if ck not in dropped_found or lst[0].idx < dropped_found[ck][0][0].idx:
                dropped_found[ck] = (lst, s)
    dropped_order = sorted(dropped_found, key=lambda k: dropped_found[k][0][0].idx)
    for ck in dropped_order:
        lst, s = dropped_found[ck]
        fact = lst[0].fact
        kind = fact.get("kind")
        if kind == "attribute":
            subject = fact.get("attribute")
        elif kind == "relationship":
            subject = fact.get("relation")
        else:
            subject = None
        seen = [o.run["started_at"] for o in by_all[ck]]
        claim = Claim(ck, kind, fact.get("entity_type"), fact.get("entity_name"), subject,
                      fact.get("target_name"), _most([o.value for o in lst]), 0, len(act_by_src[s]),
                      min(seen), max(seen), 0)
        recs[ck] = {"obs": [], "subj": lst[0].subj, "targ": lst[0].targ, "dropped": True, "prev": lst,
                    "claim": claim}
        order.append(ck)

    claims = [recs[ck]["claim"] for ck in order]
    claim_pos = {ck: i for i, ck in enumerate(order)}

    cv_map = {}
    for o in infos:
        if o.ck in recs:
            cv_map.setdefault((o.ck, o.value), []).append(o)
    values = [ClaimValue(k[0], k[1], len(lst), min(o.run["started_at"] for o in lst),
                         max(o.run["started_at"] for o in lst))
              for k, lst in cv_map.items()]

    found = []

    def add(did, kind, ck, vals, obs_ids, src_ids, check, fp=None):
        found.append((did, kind, ck, vals, obs_ids, src_ids, check, "|".join(vals) if fp is None else fp))

    def std(obs):
        return (sorted({o.value for o in obs}), [o.id for o in obs], sorted({o.src for o in obs}))

    for ck in order:
        rec = recs[ck]
        if rec["dropped"]:
            continue
        c = rec["claim"]
        obs = rec["obs"]
        vals, oids, sids = std(obs)
        q, s = obs[0].quote, obs[0].src
        cond = _ucond(c)
        exempt = False
        if c.kind in ("attribute", "relationship"):
            for ek in (rec["subj"], rec["targ"]):
                er = recs.get(ek)
                if er is not None and not er["dropped"] and er["claim"].kind == "entity" and _ucond(er["claim"]):
                    exempt = True
        if cond and not exempt:
            add(discrepancy_id("unstable", ck), "unstable", ck, vals, oids, sids,
                'Seen in %s of %s passes. Re-read "%s" in %s and confirm or reject: %s "%s".'
                % (c.support, c.runs, q, s, c.entity_type, c.entity_name))
        if rec["vc"]:
            ro = rec["ro"]
            res = rec["res"]
            newest = rec["newest"]
            fp = None
            if ro is not None:
                fp = "|".join(vals) + "|after " + ro.id
                check = "You resolved this to %s on %s. A newer statement on %s says %s." % (
                    res["value"], res["at"][:10], _date(ro.st), ro.value)
            elif rec["rival"]:
                byv = {}
                for o in rec["cand_obs"]:
                    byv.setdefault(o.value, []).append(o)
                reps = {v: _rep_by_source(lst) for v, lst in byv.items()}
                entries = ["%s (%s, %s)" % (v, reps[v].src, _date(reps[v].st)) for v in _by_time_desc(reps)]
                check = ("Different speakers give different values: %s. Showing the newest. It may have changed, "
                         "one may be wrong, or they may be about different things." % " and ".join(entries))
            else:
                check = "Values differ: %s. Check the quoted evidence and resolve to one value." % " / ".join(vals)
                for src in sorted(rec["src_vals"]):
                    v, t = rec["src_vals"][src]
                    if t is not None:
                        continue
                    with_v = [o for o in obs if o.src == src and o.value == v]
                    imp = [o.impossible for o in with_v if o.impossible is not None]
                    if imp:
                        check += " (%s has an impossible date %s)" % (src, min(imp))
                    elif newest is not None and v != newest:
                        if all(o.possible is not None and o.past for o in with_v):
                            check += " (%s gives it as a past figure)" % src
                        else:
                            check += " (%s has no date)" % src
            add(discrepancy_id("value_conflict", ck), "value_conflict", ck, vals, oids, sids, check, fp)
        if c.kind == "relationship" and norm(c.subject) == "supersedes":
            add(discrepancy_id("superseded", ck), "superseded", ck, vals, oids, sids,
                '"%s" replaces "%s". Confirm the earlier decision no longer holds.' % (c.entity_name, c.target_name))
        elif c.kind == "attribute" and not rec["vc"] and len(vals) >= 2:
            byv = {}
            for o in rec["cand_obs"]:
                byv.setdefault(o.value, []).append(o)
            if len(byv) >= 2:
                reps = {v: _said_last(lst) for v, lst in byv.items()}
                ordered = _by_time_desc(reps)
                head = rec["newest"] if rec["newest"] in reps else ordered[0]
                others = [v for v in ordered if v != head]
                check = "%s gave %s on %s, after %s. Confirm the earlier value no longer holds." % (
                    reps[head].label, head, _date(reps[head].st),
                    ", ".join("%s on %s" % (v, _date(reps[v].st)) for v in others))
            else:
                check = "%s was given as %s, after %s. Confirm the earlier value no longer holds." % (
                    c.subject, c.current_value, " / ".join(v for v in vals if v != c.current_value))
            add(discrepancy_id("superseded", ck), "superseded", ck, vals, oids, sids, check)
        if not cond and len(obs) == 1 and obs[0].conf < 0.7:
            add(discrepancy_id("low_support", ck), "low_support", ck, vals, oids, sids,
                'One weak sighting (confidence %s). Confirm "%s" in %s.' % (str(obs[0].conf), q, s))

    dropped_entities = {ck for ck in dropped_order if recs[ck]["claim"].kind == "entity"}
    for ck in dropped_order:
        rec = recs[ck]
        c = rec["claim"]
        if c.kind in ("attribute", "relationship") and (
                rec["subj"] in dropped_entities or rec["targ"] in dropped_entities):
            continue
        prev = rec["prev"]
        vals, oids, sids = std(prev)
        add(discrepancy_id("dropped", ck), "dropped", ck, vals, oids, sids,
            'Seen in every pass of the previous version of %s but in none of the current one. '
            'Check whether "%s" was removed or missed.' % (prev[0].src, prev[0].quote))

    seen_pairs = set()
    groups = {}
    pos = 0
    for pair in contradictions:
        a, b = pair[0], pair[1]
        if a not in recs or b not in recs or a == b:
            continue
        fs = frozenset((a, b))
        if fs in seen_pairs:
            continue
        seen_pairs.add(fs)
        sa, sb = recs[a]["subj"], recs[b]["subj"]
        if any(o.subj == sb for o in recs[a]["obs"]) or any(o.subj == sa for o in recs[b]["obs"]):
            continue
        if sa in retired or sb in retired:
            continue
        g = frozenset((sa, sb))
        score = (recs[a]["claim"].kind == "attribute") + (recs[b]["claim"].kind == "attribute")
        if g not in groups or score > groups[g][0]:
            groups[g] = (score, pos, a, b)
        pos += 1
    for _, _, a, b in sorted(groups.values(), key=lambda x: x[1]):
        first, second = sorted((a, b), key=lambda k: claim_pos[k])
        la, lb = _label(recs[first]["claim"]), _label(recs[second]["claim"])
        both = sorted(recs[first]["obs"] + recs[second]["obs"], key=lambda o: o.idx)
        add(discrepancy_id("contradiction", first + "||" + second), "contradiction", first, sorted([la, lb]),
            [o.id for o in both], sorted({o.src for o in both}),
            "These claims disagree: %s / %s. Check which one holds now." % (la, lb))

    findings = list(cross_source)
    attr_keys = set()
    for f in findings:
        fck = _get(f, "claim_key")
        if fck in recs and recs[fck]["claim"].kind == "attribute":
            attr_keys.add((recs[fck]["subj"], _get(f, "source_id"), _get(f, "entity"), _get(f, "row")))
    given = {d[0] for d in found}
    for f in findings:
        fck = _get(f, "claim_key")
        if fck not in recs:
            continue
        src, ent, row = _get(f, "source_id"), _get(f, "entity"), _get(f, "row")
        col, val = _get(f, "column"), _get(f, "value")
        rec = recs[fck]
        if rec["claim"].kind == "entity" and (rec["subj"], src, ent, row) in attr_keys:
            continue
        did = discrepancy_id("cross_source", fck + "||" + src + "#" + ent + ":" + str(row))
        if did in given:
            continue
        given.add(did)
        label = _label(rec["claim"])
        obs = rec["obs"]
        add(did, "cross_source", fck, sorted([label, "%s row %s: %s = %s" % (ent, row, col, val)]),
            [o.id for o in obs], sorted({o.src for o in obs} | {src}),
            'The conversations say %s; %s row %s has %s = "%s". Check which is right and correct the other.'
            % (label, src, row, col, val))

    for d in disputes:
        dck = _get(d, "claim_key")
        if dck not in recs:
            continue
        src = _get(d, "source_id")
        cors = list(_get(d, "corrections"))
        ids = [_get(c, "correction_id") for c in cors]
        shown = ["not a fact" if _get(c, "value") is None else str(_get(c, "value")) for c in cors]
        parts = []
        for c, v in zip(cors, shown):
            part = "%s corrected this to %s on %s" % (_get(c, "actor"), v, _get(c, "at")[:10])
            if _get(c, "note") is not None:
                part += " (%s)" % _get(c, "note")
            parts.append(part)
        add(discrepancy_id("correction_conflict", dck + "||" + "|".join(ids)), "correction_conflict", dck,
            sorted(set(shown)), [o.id for o in recs[dck]["obs"] if o.src == src], [src],
            "; ".join(parts) + ". Settle it: withdraw one with factpull correct --withdraw ID.")

    new_events = []

    def event(did, action, fp, note=None):
        return {"event_id": _sha16(did + "|" + action + "|" + now), "at": now, "discrepancy_id": did,
                "action": action, "actor": "rule:detector", "note": note, "value": None, "fingerprint": fp}

    discrepancies = []
    for did, kind, ck, vals, oids, sids, check, fp in found:
        evs = list(ev_by_id.get(did, []))
        if not evs:
            action = "accepted" if kind == "superseded" else "opened"
            e = event(did, action, fp)
            new_events.append(e)
            evs.append(e)
            status = "accepted" if kind == "superseded" else "open"
        else:
            la = evs[-1].get("action")
            sfp = evs[-1].get("fingerprint")
            if la == "closed" or (la in ("resolved", "accepted") and sfp is not None and sfp != fp
                                  and not _fp_match(sfp, fp)):
                e = event(did, "reopened", fp)
                new_events.append(e)
                evs.append(e)
                status = "open"
            elif la in ("resolved", "accepted"):
                status = la
            else:
                status = "open"
        opened_at = None
        for e in evs:
            if e.get("action") in ("opened", "reopened"):
                opened_at = e["at"]
        discrepancies.append(Discrepancy(did, kind, ck, status, vals, oids, sids, check, opened_at))

    detected = {d.discrepancy_id for d in discrepancies}
    single = {}
    for ck in by_all:
        for k in ("unstable", "value_conflict", "superseded", "low_support", "dropped"):
            single[discrepancy_id(k, ck)] = ck

    def closing_note(ck):
        if ck in closing_notes:
            return closing_notes[ck]
        for o in by_all.get(ck, []):
            k2 = ckey(o.fact)
            if k2 in closing_notes:
                return closing_notes[k2]
        return None

    for did, evs in ev_by_id.items():
        if did in detected or evs[-1].get("action") not in ("opened", "reopened"):
            continue
        note = "no longer observed"
        ck = single.get(did)
        if ck is not None:
            note = closing_note(ck) or note
        new_events.append(event(did, "closed", None, note))

    return Detection(claims, values, discrepancies, new_events)
