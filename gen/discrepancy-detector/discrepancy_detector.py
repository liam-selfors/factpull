"""Discrepancy Detector: finds where the facts in a ledger disagree."""

import datetime
import hashlib
import importlib.util
import os
import re
import sys
from collections import Counter
from dataclasses import dataclass
from types import SimpleNamespace

MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11,
    "december": 12,
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8,
    "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}

KINDS = ("unstable", "value_conflict", "superseded", "low_support", "dropped",
         "contradiction", "cross_source")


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


# ---------------------------------------------------------------- loading

def _get(obj, name):
    if isinstance(obj, dict):
        return obj.get(name)
    return getattr(obj, name)


def _tool_root():
    p = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(p) != "gen" and os.path.dirname(p) != p:
        p = os.path.dirname(p)
    return os.path.dirname(p)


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


# ---------------------------------------------------------------- ids

def discrepancy_id(kind, claim_key):
    return hashlib.sha256((kind + "|" + claim_key).encode("utf-8")).hexdigest()[:16]


def _event(did, action, now, fingerprint, note=None):
    return {
        "event_id": hashlib.sha256((did + "|" + action + "|" + now).encode("utf-8")).hexdigest()[:16],
        "at": now,
        "discrepancy_id": did,
        "action": action,
        "actor": "rule:detector",
        "note": note,
        "value": None,
        "fingerprint": fingerprint,
    }


# ---------------------------------------------------------------- canonical

_M = r"([a-z]+)\.?"
_D = r"(\d{1,2})(?:st|nd|rd|th)?"
_Y = r"(\d{4})"
_F1 = re.compile(r"(\d{4})([-/])(\d{1,2})\2(\d{1,2})")
_F2 = re.compile(r"(\d{4})-(\d{1,2})")
_F3_MDY = re.compile(_M + " " + _D + ",? " + _Y)
_F3_DMY = re.compile(_D + " " + _M + ",? " + _Y)
_F4 = re.compile(_M + ",? " + _Y)
_F5 = re.compile(r"(-?\d+(?:\.\d+)?) ?((?:[^\W\d_]|%)+)")
_MULTIPLIERS = ("k", "m", "mm", "b", "bn", "mn")


def _ymd(y, m, d):
    try:
        datetime.date(int(y), int(m), int(d))
    except ValueError:
        return None
    return "%04d-%02d-%02d" % (int(y), int(m), int(d))


def canonical(text):
    m = _F1.fullmatch(text)
    if m:
        r = _ymd(m.group(1), m.group(3), m.group(4))
        if r:
            return r
    m = _F2.fullmatch(text)
    if m:
        r = _ymd(m.group(1), m.group(2), 1)
        if r:
            return r[:7]
    m = _F3_MDY.fullmatch(text)
    if m and m.group(1) in MONTHS:
        r = _ymd(m.group(3), MONTHS[m.group(1)], m.group(2))
        if r:
            return r
    m = _F3_DMY.fullmatch(text)
    if m and m.group(2) in MONTHS:
        r = _ymd(m.group(3), MONTHS[m.group(2)], m.group(1))
        if r:
            return r
    m = _F4.fullmatch(text)
    if m and m.group(1) in MONTHS:
        r = _ymd(m.group(2), MONTHS[m.group(1)], 1)
        if r:
            return r[:7]
    m = _F5.fullmatch(text)
    if m and m.group(2) not in _MULTIPLIERS:
        return m.group(1) + " " + m.group(2)
    return text


# ---------------------------------------------------------------- said times

_PREC = {"time": 16, "day": 10, "month": 7, "year": 4}
_DATE = {"time": 10, "day": 10, "month": 7, "year": 4}


def _same(a, b):
    n = min(_PREC[a[1]], _PREC[b[1]])
    return a[0][:n] == b[0][:n]


def _later(a, b):
    return not _same(a, b) and a[0] > b[0]


def _date(w):
    return w[0][:_DATE[w[1]]]


def _after(c, b):
    """Whether observation c is said at or after b (ties: c, later in the ledger)."""
    if (c.when is None) != (b.when is None):
        return c.when is not None
    if c.when is not None and not _same(c.when, b.when):
        return c.when[0] > b.when[0]
    return c.start >= b.start


_PAST = (("used", "to"), ("previously",), ("originally",), ("formerly",),
         ("no", "longer"), ("instead", "of"))


def _word(tok):
    i, j = 0, len(tok)
    while i < j and not tok[i].isalnum():
        i += 1
    while j > i and not tok[j - 1].isalnum():
        j -= 1
    return tok[i:j].casefold()


def _occurs(words, target):
    acc = ""
    for w in words:
        acc += w.replace(",", "")
        if acc == target:
            return True
    return False


def _marked_past(quote, value):
    words = [_word(t) for t in quote.split()]
    target = value.casefold().replace(" ", "").replace(",", "")
    for i in range(len(words)):
        for ph in _PAST:
            j = i + len(ph)
            if tuple(words[i:j]) != ph:
                continue
            for k in range(j, min(j + 4, len(words))):
                if _occurs(words[k:], target):
                    return True
                if any(ch.isdigit() for ch in words[k]) or words[k] in ("now", "to", "is"):
                    break
    return False


# ---------------------------------------------------------------- helpers

def _mp(run):
    return (run["model"], run["prompt_version"])


def _most(counts):
    return min(counts, key=lambda v: (-counts[v], v))


def _subject(fact):
    return {"attribute": fact.get("attribute"), "relationship": fact.get("relation")}.get(fact["kind"])


def _label(c):
    s = '%s "%s"' % (c.entity_type, c.entity_name)
    if c.kind == "attribute":
        s += ": %s = %s" % (c.subject, c.current_value)
    elif c.kind == "relationship":
        s += ' %s "%s"' % (c.subject, c.target_name)
    return s


# ---------------------------------------------------------------- detect

def detect(ledger, current, *, now, contradictions=(), cross_source=(),
           judgments=None, said=None, repo_root="."):
    fl = _load_fact_ledger(repo_root)
    judgments = judgments or {}
    said = said or {}
    runs = list(_get(ledger, "runs"))
    observations = list(_get(ledger, "observations"))
    events = list(_get(ledger, "events"))
    limit = (datetime.datetime.strptime(now, "%Y-%m-%dT%H:%M:%SZ")
             + datetime.timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")

    # active runs
    run_by_id = {r["run_id"]: r for r in runs}
    latest = {}
    for r in runs:
        if current.get(r["source_id"]) == r["content_hash"]:
            b = latest.get(r["source_id"])
            if b is None or r["started_at"] >= b["started_at"]:
                latest[r["source_id"]] = r
    active_runs = [r for r in runs
                   if current.get(r["source_id"]) == r["content_hash"]
                   and _mp(r) == _mp(latest[r["source_id"]])]
    active_ids = {r["run_id"] for r in active_runs}

    def entity_key(t, n):
        return fl.claim_key({"kind": "entity", "entity_type": t, "entity_name": n})

    # observations
    infos = []
    for i, o in enumerate(observations):
        fact = o["fact"]
        run = run_by_id[o["run_id"]]
        src = run["source_id"]
        kind = fact["kind"]
        ev = fact["evidence"]
        loc = ev.get("location") or {}
        start = loc.get("start")
        if kind == "attribute":
            raw = fact.get("value")
            raw = ("true" if raw else "false") if isinstance(raw, bool) else str(raw)
            value = canonical(fl.normalize(raw))
        else:
            value = "true"
        quote = ev.get("quote") or ""
        entry = said.get(src, {}).get(o.get("message_id"))
        when = None
        impossible = None
        if entry is not None:
            if entry[0] > limit or entry[0] < "1990-01-01T00:00:00Z":
                impossible = entry[0]
            else:
                when = (entry[0], entry[1])
        if kind == "attribute" and _marked_past(quote, value):
            when = None
        infos.append(SimpleNamespace(
            idx=i, oid=o["observation_id"], ck=o["claim_key"], fact=fact, kind=kind,
            run_id=o["run_id"], src=src, started=run["started_at"],
            active=o["run_id"] in active_ids, value=value,
            subj=o.get("entity_key") or entity_key(fact["entity_type"], fact["entity_name"]),
            tgt=(o.get("target_key") or entity_key(fact.get("target_type"), fact.get("target_name")))
            if kind == "relationship" else None,
            when=when, impossible=impossible, start=-1 if start is None else start,
            quote=quote, confidence=ev.get("confidence")))

    act = [x for x in infos if x.active]
    all_by = {}
    for x in infos:
        all_by.setdefault(x.ck, []).append(x)
    act_by = {}
    for x in act:
        act_by.setdefault(x.ck, []).append(x)

    retired = {x.tgt for x in act
               if x.kind == "relationship" and _subject(act_by[x.ck][0].fact) == "supersedes"}

    # audit state
    last_event = {}
    latest_resolved = {}
    latest_open = {}
    for e in events:
        did = e["discrepancy_id"]
        last_event[did] = e
        if e["action"] == "resolved":
            latest_resolved[did] = e
        if e["action"] in ("opened", "reopened"):
            latest_open[did] = e["at"]

    def settle(did, kind, fp):
        last = last_event.get(did)
        action = None
        if last is None:
            action = "accepted" if kind == "superseded" else "opened"
            status = "accepted" if kind == "superseded" else "open"
        elif last["action"] == "closed" or (
                last["action"] in ("resolved", "accepted")
                and last.get("fingerprint") is not None and last.get("fingerprint") != fp):
            action, status = "reopened", "open"
        elif last["action"] in ("resolved", "accepted"):
            status = last["action"]
        else:
            status = "open"
        new = _event(did, action, now, fp) if action else None
        opened_at = now if action in ("opened", "reopened") else latest_open.get(did)
        return status, new, opened_at

    # claims
    an = {}
    claims = []
    for ck in act_by:
        xs = act_by[ck]
        first = xs[0]
        srcs = {x.src for x in xs}
        group = [r for r in active_runs if r["source_id"] in srcs]
        support = len({x.run_id for x in xs})
        pool = [x for x in xs if x.subj not in retired] or xs
        by_run = {}
        for x in pool:
            if x.run_id not in by_run or _after(x, by_run[x.run_id]):
                by_run[x.run_id] = x
        per_src = {}
        for x in by_run.values():
            per_src.setdefault(x.src, []).append(x.value)
        svs = []
        for src in sorted(per_src):
            counts = Counter(per_src[src])
            v = _most(counts)
            t = None
            for x in xs:
                if x.src == src and x.value == v and x.when is not None and (t is None or _later(x.when, t)):
                    t = x.when
            svs.append(SimpleNamespace(src=src, value=v, votes=counts[v], when=t))
        dated = [s for s in svs if s.when is not None]
        newest = None
        newest_sv = None
        tie = []
        if dated:
            newest_sv = dated[0]
            for s in dated[1:]:
                if _later(s.when, newest_sv.when):
                    newest_sv = s
            tie = [s for s in dated if _same(s.when, newest_sv.when)]
            tie_votes = {}
            for s in tie:
                tie_votes[s.value] = tie_votes.get(s.value, 0) + s.votes
            newest = _most(tie_votes)
        values = sorted({x.value for x in xs})

        did_vc = discrepancy_id("value_conflict", ck)
        res = latest_resolved.get(did_vc)
        newer = None
        if res is not None:
            old = [x.when for x in all_by[ck] if x.started <= res["at"] and x.when is not None]
            for x in xs:
                if (x.started > res["at"] and x.when is not None and x.value != res["value"]
                        and all(_later(x.when, w) for w in old)):
                    if newer is None or not _later(newer.when, x.when):
                        newer = x

        j = judgments.get(ck)
        verdict = j.get("verdict") if j else None
        conflict = first.kind == "attribute" and verdict not in ("same", "different") and (
            any(len(set(vs)) >= 2 for vs in per_src.values())
            or len({s.value for s in tie}) >= 2
            or (bool(dated) and any(s.when is None and s.value != newest for s in svs))
            or (not dated and len({s.value for s in svs}) >= 2)
            or newer is not None)
        vc_fp = "|".join(values) + ("|after " + newer.oid if newer is not None else "")
        vc_status = settle(did_vc, "value_conflict", vc_fp)[0] if conflict else None

        last_action = last_event.get(did_vc, {}).get("action")
        if (last_action == "resolved" and vc_status != "open") or (newer is not None and vc_status == "open"):
            current_value = res["value"]
        elif verdict == "same" and j.get("value") is not None:
            current_value = canonical(fl.normalize(j.get("value")))
        elif newest is not None:
            current_value = newest
        else:
            votes = {}
            for s in svs:
                votes[s.value] = votes.get(s.value, 0) + s.votes
            current_value = _most(votes)

        fact = first.fact
        claim = Claim(
            claim_key=ck, kind=fact["kind"], entity_type=fact["entity_type"],
            entity_name=fact["entity_name"], subject=_subject(fact),
            target_name=fact.get("target_name"), current_value=current_value,
            support=support, runs=len(group),
            first_seen=min(x.started for x in all_by[ck]),
            last_seen=max(x.started for x in all_by[ck]))
        claims.append(claim)
        an[ck] = SimpleNamespace(
            xs=xs, svs=svs, dated=dated, newest=newest, newest_sv=newest_sv,
            values=values, res=res, newer=newer, conflict=conflict, vc_fp=vc_fp,
            unstable=len(group) >= 2 and 0 < support < len(group))

    # dropped claims
    prev_ids = set()
    dropped = set()
    for src in latest:
        p = None
        for r in runs:
            if r["source_id"] == src and r["content_hash"] != current[src] and (
                    p is None or r["started_at"] >= p["started_at"]):
                p = r
        if p is None:
            continue
        pr = {r["run_id"] for r in runs
              if r["source_id"] == src and r["content_hash"] == p["content_hash"] and _mp(r) == _mp(p)}
        prev_ids |= pr
        seen = [{x.ck for x in infos if x.run_id == rid} for rid in pr]
        dropped |= set.intersection(*seen) - set(act_by)
    prev_by = {}
    for x in infos:
        if x.run_id in prev_ids and x.ck in dropped:
            prev_by.setdefault(x.ck, []).append(x)
    for ck, xs in prev_by.items():
        f = xs[0]
        fact = f.fact
        claims.append(Claim(
            claim_key=ck, kind=fact["kind"], entity_type=fact["entity_type"],
            entity_name=fact["entity_name"], subject=_subject(fact),
            target_name=fact.get("target_name"),
            current_value=_most(Counter(x.value for x in xs)),
            support=0, runs=len([r for r in active_runs if r["source_id"] == f.src]),
            first_seen=min(x.started for x in all_by[ck]),
            last_seen=max(x.started for x in all_by[ck])))

    claim_by = {c.claim_key: c for c in claims}
    pos = {c.claim_key: i for i, c in enumerate(claims)}
    subj_of = {}
    tgt_of = {}
    for ck in claim_by:
        f = (act_by.get(ck) or prev_by[ck])[0]
        subj_of[ck] = f.subj
        tgt_of[ck] = f.tgt

    # values
    cv_map = {}
    for x in infos:
        if x.ck in claim_by:
            k = (x.ck, x.value)
            if k not in cv_map:
                cv_map[k] = ClaimValue(x.ck, x.value, 0, x.started, x.started)
            cv = cv_map[k]
            cv.observations += 1
            cv.first_seen = min(cv.first_seen, x.started)
            cv.last_seen = max(cv.last_seen, x.started)

    # discrepancies
    discs = []
    new_events = []
    detected = set()

    def add(did, kind, ck, values, oids, sids, check, fp):
        status, new, opened_at = settle(did, kind, fp)
        if new is not None:
            new_events.append(new)
        detected.add(did)
        discs.append(Discrepancy(did, kind, ck, status, values, oids, sids, check, opened_at))

    unst = {ck: a.unstable for ck, a in an.items()}
    for c in claims:
        ck = c.claim_key
        if ck not in an:
            continue
        a = an[ck]
        xs = a.xs
        q, s = xs[0].quote, xs[0].src
        oids = [x.oid for x in xs]
        sids = sorted({x.src for x in xs})
        fp = "|".join(a.values)
        echo = c.kind != "entity" and (unst.get(subj_of[ck]) or unst.get(tgt_of[ck]))
        if a.unstable and not echo:
            add(discrepancy_id("unstable", ck), "unstable", ck, a.values, oids, sids,
                'Seen in %d of %d passes. Re-read "%s" in %s and confirm or reject: %s "%s".'
                % (c.support, c.runs, q, s, c.entity_type, c.entity_name), fp)
        if a.conflict:
            if a.newer is not None:
                check = "You resolved this to %s on %s. A newer statement on %s says %s." % (
                    a.res["value"], a.res["at"][:10], _date(a.newer.when), a.newer.value)
            else:
                check = "Values differ: %s. Check the quoted evidence and resolve to one value." % " / ".join(a.values)
                for sv in a.svs:
                    if sv.when is not None:
                        continue
                    imp = [x.impossible for x in xs
                           if x.src == sv.src and x.value == sv.value and x.impossible is not None]
                    if imp:
                        check += " (%s has an impossible date %s)" % (sv.src, min(imp))
                    elif a.newest is not None and sv.value != a.newest:
                        check += " (%s has no date)" % sv.src
            add(discrepancy_id("value_conflict", ck), "value_conflict", ck, a.values, oids, sids,
                check, a.vc_fp)
        if c.kind == "relationship" and c.subject == "supersedes":
            add(discrepancy_id("superseded", ck), "superseded", ck, a.values, oids, sids,
                '"%s" replaces "%s". Confirm the earlier decision no longer holds.'
                % (c.entity_name, c.target_name), fp)
        elif c.kind == "attribute" and not a.conflict and len(a.values) >= 2:
            if len({sv.value for sv in a.dated}) >= 2:
                others = sorted((sv for sv in a.dated if sv.value != c.current_value), key=lambda sv: sv.value)
                others.sort(key=lambda sv: sv.when[0], reverse=True)
                parts = list(dict.fromkeys("%s on %s" % (sv.value, _date(sv.when)) for sv in others))
                check = "%s changed to %s on %s; earlier %s. Confirm the earlier value no longer holds." % (
                    c.subject, c.current_value, _date(a.newest_sv.when), ", ".join(parts))
            else:
                check = "%s changed to %s; earlier %s. Confirm the earlier value no longer holds." % (
                    c.subject, c.current_value,
                    " / ".join(v for v in a.values if v != c.current_value))
            add(discrepancy_id("superseded", ck), "superseded", ck, a.values, oids, sids, check, fp)
        if not a.unstable and len(xs) == 1 and xs[0].confidence < 0.7:
            add(discrepancy_id("low_support", ck), "low_support", ck, a.values, oids, sids,
                'One weak sighting (confidence %s). Confirm "%s" in %s.' % (str(xs[0].confidence), q, s), fp)

    dropped_entities = {ck for ck in prev_by if claim_by[ck].kind == "entity"}
    for ck, xs in prev_by.items():
        c = claim_by[ck]
        if c.kind != "entity" and (subj_of[ck] in dropped_entities or tgt_of[ck] in dropped_entities):
            continue
        values = sorted({x.value for x in xs})
        add(discrepancy_id("dropped", ck), "dropped", ck, values, [x.oid for x in xs],
            sorted({x.src for x in xs}),
            'Seen in every pass of the previous version of %s but in none of the current one. '
            'Check whether "%s" was removed or missed.' % (xs[0].src, xs[0].quote),
            "|".join(values))

    # contradictions
    seen_pairs = set()
    kept = {}
    for i, (a, b) in enumerate(contradictions):
        if a not in claim_by or b not in claim_by or a == b:
            continue
        pair = frozenset((a, b))
        if pair in seen_pairs:
            continue
        seen_pairs.add(pair)
        sa, sb = subj_of[a], subj_of[b]
        if any(x.subj == sb for x in act_by.get(a, [])) or any(x.subj == sa for x in act_by.get(b, [])):
            continue
        if sa in retired or sb in retired:
            continue
        g = frozenset((sa, sb))
        n = sum(claim_by[k].kind == "attribute" for k in (a, b))
        if g not in kept or n > kept[g][1]:
            kept[g] = ((a, b), n, i)
    for (a, b), _, _ in sorted(kept.values(), key=lambda t: t[2]):
        first, second = sorted((a, b), key=pos.__getitem__)
        la, lb = _label(claim_by[first]), _label(claim_by[second])
        xs = sorted(act_by.get(first, []) + act_by.get(second, []), key=lambda x: x.idx)
        values = sorted([la, lb])
        add(discrepancy_id("contradiction", first + "||" + second), "contradiction", first, values,
            [x.oid for x in xs], sorted({x.src for x in xs}),
            "These claims disagree: %s / %s. Check which one holds now." % (la, lb),
            "|".join(values))

    # cross-source findings
    attr_finds = {(subj_of[f["claim_key"]], f["source_id"], f["entity"], f["row"])
                  for f in cross_source
                  if f["claim_key"] in claim_by and claim_by[f["claim_key"]].kind == "attribute"}
    given = set()
    for f in cross_source:
        ck = f["claim_key"]
        if ck not in claim_by:
            continue
        did = discrepancy_id("cross_source", "%s||%s#%s:%s" % (ck, f["source_id"], f["entity"], str(f["row"])))
        if did in given:
            continue
        c = claim_by[ck]
        if c.kind == "entity" and (subj_of[ck], f["source_id"], f["entity"], f["row"]) in attr_finds:
            continue
        given.add(did)
        xs = act_by.get(ck, [])
        label = _label(c)
        values = sorted([label, "%s row %s: %s = %s" % (f["entity"], f["row"], f["column"], f["value"])])
        add(did, "cross_source", ck, values, [x.oid for x in xs],
            sorted({x.src for x in xs} | {f["source_id"]}),
            'The conversations say %s; %s row %s has %s = "%s". Check which is right and correct the other.'
            % (label, f["source_id"], f["row"], f["column"], f["value"]),
            "|".join(values))

    # closings
    for did, e in last_event.items():
        if e["action"] in ("opened", "reopened") and did not in detected:
            new_events.append(_event(did, "closed", now, None, "no longer observed"))

    return Detection(claims, list(cv_map.values()), discs, new_events)
