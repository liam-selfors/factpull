"""Discrepancy detector: finds where the facts of a fact ledger disagree."""

import datetime
import functools
import hashlib
import importlib.util
import os
import re
import sys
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
    entity_type: object
    entity_name: object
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


def _g(obj, name, default=None):
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _tool_root():
    path = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(path) != "gen" and os.path.dirname(path) != path:
        path = os.path.dirname(path)
    return os.path.dirname(path)


def _load(repo_root, slug):
    name = slug.replace("-", "_")
    directory = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(directory):
        directory = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(directory, name + ".py"))
    module = sys.modules.get(name)
    if module is not None and os.path.realpath(getattr(module, "__file__", None) or "") == path:
        return module
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def discrepancy_id(kind, claim_key):
    return _sha16(kind + "|" + claim_key)


def _latest_run(runs):
    return max(reversed(runs), key=lambda r: r["started_at"], default=None)


def active_runs(runs, current):
    candidates = {}
    for run in runs:
        if run.get("kind") != "correction" and current.get(run["source_id"]) == run["content_hash"]:
            candidates.setdefault(run["source_id"], []).append(run)
    chosen = {source: _latest_run(found) for source, found in candidates.items()}
    out = set()
    for run in runs:
        if current.get(run["source_id"]) != run["content_hash"]:
            continue
        if run.get("kind") == "correction":
            out.add(run["run_id"])
        else:
            best = chosen[run["source_id"]]
            if (run["model"], run["prompt_version"]) == (best["model"], best["prompt_version"]):
                out.add(run["run_id"])
    return out


# ---------------------------------------------------------------- canonical

_MONTH = "(" + "|".join(sorted(MONTHS, key=len, reverse=True)) + r")\.?"
_DAY = r"([0-9]{1,2})(?:st|nd|rd|th)?"
_YEAR = r"([0-9]{4})"
_GROUPED = r"-?[1-9][0-9]{0,2}(?:,[0-9]{3})+(?:\.[0-9]+)?"
_NUMBER = "(?:" + _GROUPED + r"|-?[0-9]+(?:\.[0-9]+)?)"
_MULTIPLIERS = {"k", "m", "mm", "b", "bn", "mn"}


def _real(year, month, day):
    try:
        datetime.date(int(year), int(month), int(day))
    except ValueError:
        return False
    return True


def canonical(text):
    m = re.fullmatch(r"([0-9]{4})([-/])([0-9]{1,2})\2([0-9]{1,2})", text)
    if m and _real(m[1], m[3], m[4]):
        return f"{m[1]}-{int(m[3]):02d}-{int(m[4]):02d}"
    m = re.fullmatch(r"([0-9]{4})-([0-9]{1,2})", text)
    if m and _real(m[1], m[2], 1):
        return f"{m[1]}-{int(m[2]):02d}"
    for pattern, (y, mo, d) in ((_MONTH + " " + _DAY + ",? " + _YEAR, (3, 1, 2)),
                                (_DAY + " " + _MONTH + ",? " + _YEAR, (3, 2, 1))):
        m = re.fullmatch(pattern, text)
        if m and _real(m[y], MONTHS[m[mo]], m[d]):
            return f"{m[y]}-{MONTHS[m[mo]]:02d}-{int(m[d]):02d}"
    m = re.fullmatch(_MONTH + ",? " + _YEAR, text)
    if m:
        return f"{m[2]}-{MONTHS[m[1]]:02d}"
    m = re.fullmatch("(" + _NUMBER + r") ?((?:[^\W\d_]|%)+)", text)
    if m and m[2] not in _MULTIPLIERS:
        return m[1].replace(",", "") + " " + m[2]
    m = re.fullmatch("([$€£]?)(" + _GROUPED + ")", text)
    if m:
        return m[1] + m[2].replace(",", "")
    return text


# ---------------------------------------------------------------- said times

_PREFIX = {"time": 16, "day": 10, "month": 7, "year": 4}
_DATE = {"time": 10, "day": 10, "month": 7, "year": 4}
_PHRASES = [p.split() for p in ("used to", "previously", "originally", "formerly", "no longer", "instead of")]
_STOP = {"now", "to", "is"}


def _same(a, b):
    n = min(_PREFIX[a[1]], _PREFIX[b[1]])
    return a[0][:n] == b[0][:n]


def _later(a, b):
    return not _same(a, b) and a[0] > b[0]


def _date_of(said):
    return said[0][:_DATE[said[1]]]


def _words(text):
    out = []
    for token in text.split():
        i, j = 0, len(token)
        while i < j and not token[i].isalnum():
            i += 1
        while j > i and not token[j - 1].isalnum():
            j -= 1
        if i < j:
            out.append(token[i:j].casefold())
    return out


def _occurs(words, start, target):
    acc = ""
    for word in words[start:]:
        acc += word.replace(",", "")
        if acc == target:
            return True
        if not target.startswith(acc):
            return False
    return False


def _marked_past(quote, value):
    target = value.casefold().replace(" ", "").replace(",", "")
    words = _words(quote)
    for i in range(len(words)):
        for phrase in _PHRASES:
            if words[i:i + len(phrase)] != phrase:
                continue
            j = i + len(phrase)
            for k in range(4):
                if _occurs(words, j + k, target):
                    return True
                if j + k >= len(words):
                    break
                word = words[j + k]
                if word in _STOP or any(c.isdigit() for c in word):
                    break
    return False


def _latest(items):
    return [o for o in items if not any(_later(p["said"], o["said"]) for p in items)]


def _said_last(items):
    dated = [o for o in items if o["said"]]
    pool = _latest(dated) or items
    return max(pool, key=lambda o: (o["start"], o["idx"]))


def _latest_time(items):
    return max((o["said"] for o in items if o["said"]), key=lambda t: t[0], default=None)


def _rep(items):
    pool = _latest(items)
    source = min(o["sid"] for o in pool)
    return _said_last([o for o in pool if o["sid"] == source])


def _ordered(statements):
    entries = [(v, _rep([o for o in statements if o["value"] == v]))
               for v in sorted({o["value"] for o in statements})]

    def cmp(a, b):
        if _later(a[1]["said"], b[1]["said"]):
            return -1
        if _later(b[1]["said"], a[1]["said"]):
            return 1
        return (a[0] > b[0]) - (a[0] < b[0])

    return sorted(entries, key=functools.cmp_to_key(cmp))


def _count(values):
    counts = {}
    for v in values:
        counts[v] = counts.get(v, 0) + 1
    return counts


def _most(counts):
    return min(counts, key=lambda v: (-counts[v], v), default=None)


def _subject(fact):
    kind = fact["kind"]
    if kind == "attribute":
        return fact.get("attribute")
    if kind == "relationship":
        return fact.get("relation")
    return None


def _label(claim):
    text = f'{claim.entity_type} "{claim.entity_name}"'
    if claim.kind == "attribute":
        text += f": {claim.subject} = {claim.current_value}"
    if claim.kind == "relationship":
        text += f' {claim.subject} "{claim.target_name}"'
    return text


def _observation(idx, ob, run, active, said, names, latest_possible, normalize, key_of):
    fact = ob["fact"]
    kind = fact["kind"]
    source_id = run["source_id"]
    shown = normalize(str(fact.get("value"))) if kind == "attribute" else "true"
    evidence = fact.get("evidence") or {}
    start = (evidence.get("location") or {}).get("start")
    entry = said.get(source_id, {}).get(ob.get("message_id"))
    raw_time = None if entry is None else entry[0]
    speaker = None
    if entry is not None and len(entry) > 2 and isinstance(entry[2], str) and entry[2]:
        speaker = entry[2]
    impossible = raw_time is not None and (raw_time > latest_possible or raw_time < "1990-01-01T00:00:00Z")
    possible = raw_time is not None and not impossible
    past = kind == "attribute" and _marked_past(evidence.get("quote") or "", shown)
    tek = None
    if kind == "relationship":
        tek = ob.get("target_key") or key_of({"kind": "entity", "entity_type": fact.get("target_type"),
                                              "entity_name": fact.get("target_name")})
    return {
        "idx": idx,
        "oid": ob["observation_id"],
        "ck": ob["claim_key"],
        "fact": fact,
        "kind": kind,
        "run": run,
        "sid": source_id,
        "active": run["run_id"] in active,
        "value": canonical(shown),
        "quote": evidence.get("quote"),
        "confidence": evidence.get("confidence"),
        "start": -1 if start is None else start,
        "said": (raw_time, entry[1]) if possible and not past else None,
        "raw_time": raw_time,
        "impossible": impossible,
        "possible": possible,
        "past": past,
        "speaker": speaker,
        "label": names.get(speaker, speaker) if speaker else source_id,
        "sek": ob.get("entity_key") or key_of({"kind": "entity", "entity_type": fact.get("entity_type"),
                                               "entity_name": fact.get("entity_name")}),
        "tek": tek,
        "entered": ob.get("entered_by") is not None,
    }


def _newer(resolution, items, everything, normalize):
    at = resolution["at"]
    value = canonical(normalize(str(resolution["value"])))
    before = [o["said"] for o in everything if o["said"] and o["run"]["started_at"] <= at]
    newer = [o for o in items
             if o["said"] and o["run"]["started_at"] > at and o["value"] != value
             and all(_later(o["said"], b) for b in before)]
    return max(_latest(newer), key=lambda o: o["idx"], default=None)


def _conflict_check(info):
    reopener = info["reopener"]
    newest = info["newest"]
    if reopener is not None:
        res = info["resolution"]
        return (f"You resolved this to {res['value']} on {res['at'][:10]}. "
                f"A newer statement on {_date_of(reopener['said'])} says {reopener['value']}.")
    if info["rival"]:
        entries = " and ".join(f"{v} ({rep['sid']}, {_date_of(rep['said'])})"
                               for v, rep in _ordered(info["statements"]))
        return (f"Different speakers give different values: {entries}. Showing the newest. "
                "It may have changed, one may be wrong, or they may be about different things.")
    text = "Values differ: " + " / ".join(info["values"]) + ". Check the quoted evidence and resolve to one value."
    for source, value, _, _ in sorted(info["undated_sv"]):
        its = [o for o in info["items"] if o["sid"] == source and o["value"] == value]
        impossible = [o["raw_time"] for o in its if o["impossible"]]
        if impossible:
            text += f" ({source} has an impossible date {min(impossible)})"
        elif newest is not None and value != newest:
            if all(o["possible"] and o["past"] for o in its):
                text += f" ({source} gives it as a past figure)"
            else:
                text += f" ({source} has no date)"
    return text


def _superseded_check(claim, info):
    if claim.kind == "relationship":
        return f'"{claim.entity_name}" replaces "{claim.target_name}". Confirm the earlier decision no longer holds.'
    newest = info["newest"]
    statements = info["statements"]
    if newest is not None and len({o["value"] for o in statements}) > 1:
        rep = _rep([o for o in info["items"] if o["said"] and o["value"] == newest])
        others = _ordered([o for o in statements if o["value"] != newest])
        return (f"{rep['label']} gave {newest} on {_date_of(rep['said'])}, after "
                + ", ".join(f"{v} on {_date_of(r['said'])}" for v, r in others)
                + ". Confirm the earlier value no longer holds.")
    others = " / ".join(v for v in info["values"] if v != claim.current_value)
    return (f"{claim.subject} was given as {claim.current_value}, after {others}. "
            "Confirm the earlier value no longer holds.")


def _fingerprint_matches(saved, current):
    if saved == current:
        return True
    parts = saved.split("|")
    tail = [parts.pop()] if parts[-1].startswith("after ") else []
    return "|".join(sorted({canonical(p) for p in parts}) + tail) == current


def detect(ledger, current, *, now, contradictions=(), cross_source=(), judgments=None, said=None,
           names=None, closing_notes=None, disputes=(), repo_root="."):
    fact_ledger = _load(repo_root, "fact-ledger")
    normalize = _g(fact_ledger, "normalize")
    key_of = _g(fact_ledger, "claim_key")
    judgments = judgments or {}
    said = said or {}
    names = names or {}
    closing_notes = closing_notes or {}
    runs = list(_g(ledger, "runs"))
    events = list(_g(ledger, "events"))
    run_by_id = {run["run_id"]: run for run in runs}
    active = active_runs(runs, current)
    latest_possible = (datetime.datetime.strptime(now, "%Y-%m-%dT%H:%M:%SZ")
                       + datetime.timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    obs = [_observation(idx, ob, run_by_id[ob["run_id"]], active, said, names, latest_possible, normalize, key_of)
           for idx, ob in enumerate(_g(ledger, "observations"))]

    by_key = {}
    all_by_key = {}
    for o in obs:
        all_by_key.setdefault(o["ck"], []).append(o)
        if o["active"]:
            by_key.setdefault(o["ck"], []).append(o)
    retired = {o["tek"] for items in by_key.values()
               if items[0]["kind"] == "relationship" and _subject(items[0]["fact"]) == "supersedes"
               for o in items}

    ev_by = {}
    for e in events:
        ev_by.setdefault(e["discrepancy_id"], []).append(e)

    def resolution(ids):
        return next((e for e in reversed(events)
                     if e["discrepancy_id"] in ids and e["action"] == "resolved" and e.get("value") is not None),
                    None)

    def seen(ck):
        started = [o["run"]["started_at"] for o in all_by_key[ck]]
        return min(started), max(started)

    infos = {}
    for ck, items in by_key.items():
        first = items[0]
        fact = first["fact"]
        kind = first["kind"]
        subject = _subject(fact)
        sources = {o["sid"] for o in items}
        group = [r for r in runs
                 if r["run_id"] in active and r["source_id"] in sources and r.get("kind") != "correction"]
        support = len({o["run"]["run_id"] for o in items})

        by_run = {}
        for o in items:
            by_run.setdefault(o["run"]["run_id"], []).append(o)
        standing = {}
        for rid, ros in by_run.items():
            live = [o for o in ros if o["sek"] not in retired]
            if live:
                standing[rid] = _said_last(live)["value"]
        if not standing:
            standing = {rid: _said_last(ros)["value"] for rid, ros in by_run.items()}
        per_source = {}
        for rid, v in standing.items():
            per_source.setdefault(by_run[rid][0]["sid"], []).append(v)

        source_values = []
        for source in sorted({r["source_id"] for r in group} & set(per_source)):
            counts = _count(per_source[source])
            v = _most(counts)
            t = _latest_time([o for o in items if o["sid"] == source and o["value"] == v])
            source_values.append((source, v, t, counts[v]))
        dated_sv = [sv for sv in source_values if sv[2]]
        undated_sv = [sv for sv in source_values if not sv[2]]
        top_time = max((sv[2] for sv in dated_sv), key=lambda t: t[0], default=None)
        top = [sv for sv in dated_sv if _same(sv[2], top_time)]
        top_counts = {}
        for sv in top:
            top_counts[sv[1]] = top_counts.get(sv[1], 0) + sv[3]
        newest = _most(top_counts)
        group_counts = _count(standing[r["run_id"]] for r in group if r["run_id"] in standing)
        majority = min({sv[1] for sv in source_values}, key=lambda v: (-group_counts.get(v, 0), v), default=None)

        judgment = judgments.get(ck)
        verdict = _g(judgment, "verdict")
        exempt = verdict in ("same", "different")

        resolved = None
        reopener = None
        if kind == "attribute":
            ids = {discrepancy_id(k, ck) for k in VALUE_KINDS
                   if ev_by.get(discrepancy_id(k, ck), [{}])[-1].get("action") == "resolved"}
            full = resolution(ids | {discrepancy_id("value_conflict", ck)})
            if not exempt and full is not None:
                reopener = _newer(full, items, all_by_key[ck], normalize)
            resolved = full if reopener is not None else resolution(ids)

        if resolved is not None:
            current_value = resolved["value"]
        elif verdict == "same" and _g(judgment, "value") is not None:
            current_value = canonical(normalize(_g(judgment, "value")))
        elif newest is not None:
            current_value = newest
        else:
            current_value = majority

        statements = [o for o in items if o["said"] and o["sek"] not in retired]
        newest_speakers = {o["speaker"] for o in items if o["said"] and o["value"] == newest}
        rival = bool(dated_sv) and any(
            o["value"] != newest and (o["speaker"] is None or o["speaker"] not in newest_speakers)
            for o in statements)
        conflict = kind == "attribute" and not exempt and (
            any(len(set(vs)) > 1 for vs in per_source.values())
            or len({sv[1] for sv in top}) > 1
            or (bool(dated_sv) and any(sv[1] != newest for sv in undated_sv))
            or rival
            or (not dated_sv and len({sv[1] for sv in source_values}) > 1)
            or reopener is not None)
        values = sorted({o["value"] for o in items})
        superseded = ((kind == "relationship" and subject == "supersedes")
                      or (kind == "attribute" and not conflict and len(values) > 1))
        first_seen, last_seen = seen(ck)
        claim = Claim(ck, kind, fact.get("entity_type"), fact.get("entity_name"), subject, fact.get("target_name"),
                      current_value, support, len(group), first_seen, last_seen,
                      sum(1 for o in items if o["entered"]))
        infos[ck] = {
            "claim": claim, "items": items, "sek": first["sek"], "tek": first["tek"], "values": values,
            "newest": newest, "undated_sv": undated_sv, "statements": statements, "rival": rival,
            "resolution": resolved, "reopener": reopener, "conflict": conflict, "superseded": superseded,
            "unstable": len(group) >= 2 and 0 < support < len(group),
        }

    dropped_obs = {}
    for source in current:
        source_runs = [r for r in runs if r["source_id"] == source]
        old = [r for r in source_runs if r["content_hash"] != current[source]]
        last = _latest_run(old)
        if last is None or not any(r["run_id"] in active for r in source_runs):
            continue
        prev_ids = {r["run_id"] for r in old
                    if r["content_hash"] == last["content_hash"] and r["model"] == last["model"]
                    and r["prompt_version"] == last["prompt_version"]}
        prev = {}
        for o in obs:
            if o["run"]["run_id"] in prev_ids:
                prev.setdefault(o["ck"], []).append(o)
        for ck, its in prev.items():
            if ck not in by_key and {o["run"]["run_id"] for o in its} == prev_ids:
                dropped_obs.setdefault(ck, []).extend(its)

    dropped = {}
    for ck in sorted(dropped_obs, key=lambda k: min(o["idx"] for o in dropped_obs[k])):
        its = sorted(dropped_obs[ck], key=lambda o: o["idx"])
        first = its[0]
        fact = first["fact"]
        first_seen, last_seen = seen(ck)
        claim = Claim(ck, first["kind"], fact.get("entity_type"), fact.get("entity_name"), _subject(fact),
                      fact.get("target_name"), _most(_count(o["value"] for o in its)), 0,
                      sum(1 for r in runs if r["source_id"] == first["sid"] and r["run_id"] in active),
                      first_seen, last_seen)
        dropped[ck] = {"claim": claim, "items": [], "previous": its, "sek": first["sek"], "tek": first["tek"]}

    all_infos = dict(infos)
    all_infos.update(dropped)
    claims = [i["claim"] for i in all_infos.values()]
    order = {ck: n for n, ck in enumerate(all_infos)}

    claim_values = {}
    for o in obs:
        if o["ck"] in all_infos:
            claim_values.setdefault((o["ck"], o["value"]), []).append(o)
    values = [ClaimValue(ck, v, len(its), min(o["run"]["started_at"] for o in its),
                         max(o["run"]["started_at"] for o in its))
              for (ck, v), its in claim_values.items()]

    found = []

    def add(kind, ck, did, vals, oids, sids, check, fp=None):
        found.append((kind, ck, did, vals, oids, sids, check, "|".join(vals) if fp is None else fp))

    unstable_entities = {ck for ck, i in infos.items() if i["claim"].kind == "entity" and i["unstable"]}
    for ck, i in infos.items():
        claim = i["claim"]
        items = i["items"]
        q, s = items[0]["quote"], items[0]["sid"]
        vals = i["values"]
        oids = [o["oid"] for o in items]
        sids = sorted({o["sid"] for o in items})
        echoes = claim.kind in ("attribute", "relationship") and (
            i["sek"] in unstable_entities or i["tek"] in unstable_entities)
        if i["unstable"] and not echoes:
            add("unstable", ck, discrepancy_id("unstable", ck), vals, oids, sids,
                f'Seen in {claim.support} of {claim.runs} passes. Re-read "{q}" in {s} and confirm or reject: '
                f'{claim.entity_type} "{claim.entity_name}".')
        if i["conflict"]:
            fp = None if i["reopener"] is None else "|".join(vals) + "|after " + i["reopener"]["oid"]
            add("value_conflict", ck, discrepancy_id("value_conflict", ck), vals, oids, sids, _conflict_check(i), fp)
        if i["superseded"]:
            add("superseded", ck, discrepancy_id("superseded", ck), vals, oids, sids, _superseded_check(claim, i))
        if not i["unstable"] and len(items) == 1 and items[0]["confidence"] < 0.7:
            add("low_support", ck, discrepancy_id("low_support", ck), vals, oids, sids,
                f'One weak sighting (confidence {items[0]["confidence"]}). Confirm "{q}" in {s}.')

    dropped_entities = {ck for ck, d in dropped.items() if d["claim"].kind == "entity"}
    for ck, d in dropped.items():
        if d["claim"].kind in ("attribute", "relationship") and (
                d["sek"] in dropped_entities or d["tek"] in dropped_entities):
            continue
        its = d["previous"]
        add("dropped", ck, discrepancy_id("dropped", ck), sorted({o["value"] for o in its}),
            [o["oid"] for o in its], sorted({o["sid"] for o in its}),
            f'Seen in every pass of the previous version of {its[0]["sid"]} but in none of the current one. '
            f'Check whether "{its[0]["quote"]}" was removed or missed.')

    given_pairs = set()
    groups = {}
    for pos, pair in enumerate(contradictions):
        a, b = pair
        if a not in all_infos or b not in all_infos or a == b:
            continue
        sa, sb = all_infos[a]["sek"], all_infos[b]["sek"]
        if (any(o["sek"] == sb for o in all_infos[a]["items"]) or any(o["sek"] == sa for o in all_infos[b]["items"])
                or sa in retired or sb in retired):
            continue
        if frozenset((a, b)) in given_pairs:
            continue
        given_pairs.add(frozenset((a, b)))
        group = frozenset((sa, sb))
        score = (all_infos[a]["claim"].kind == "attribute") + (all_infos[b]["claim"].kind == "attribute")
        if group not in groups or score > groups[group][0]:
            groups[group] = (score, pos, a, b)
    for _, _, a, b in sorted(groups.values(), key=lambda t: t[1]):
        first, second = sorted((a, b), key=lambda k: order[k])
        labels = (_label(all_infos[first]["claim"]), _label(all_infos[second]["claim"]))
        its = sorted(all_infos[first]["items"] + all_infos[second]["items"], key=lambda o: o["idx"])
        add("contradiction", first, discrepancy_id("contradiction", first + "||" + second), sorted(labels),
            [o["oid"] for o in its], sorted({o["sid"] for o in its}),
            f"These claims disagree: {labels[0]} / {labels[1]}. Check which one holds now.")

    attribute_hits = set()
    for finding in cross_source:
        ck = _g(finding, "claim_key")
        if ck in all_infos and all_infos[ck]["claim"].kind == "attribute":
            attribute_hits.add((all_infos[ck]["sek"], _g(finding, "source_id"), _g(finding, "entity"),
                                _g(finding, "row")))
    given_cross = set()
    for finding in cross_source:
        ck = _g(finding, "claim_key")
        if ck not in all_infos:
            continue
        info = all_infos[ck]
        source, entity, row = _g(finding, "source_id"), _g(finding, "entity"), _g(finding, "row")
        column, value = _g(finding, "column"), _g(finding, "value")
        did = discrepancy_id("cross_source", ck + "||" + source + "#" + entity + ":" + str(row))
        if did in given_cross:
            continue
        if info["claim"].kind == "entity" and (info["sek"], source, entity, row) in attribute_hits:
            continue
        given_cross.add(did)
        label = _label(info["claim"])
        add("cross_source", ck, did, sorted([label, f"{entity} row {row}: {column} = {value}"]),
            [o["oid"] for o in info["items"]], sorted({o["sid"] for o in info["items"]} | {source}),
            f'The conversations say {label}; {source} row {row} has {column} = "{value}". '
            "Check which is right and correct the other.")

    for dispute in disputes:
        ck = _g(dispute, "claim_key")
        if ck not in all_infos:
            continue
        source = _g(dispute, "source_id")
        corrections = _g(dispute, "corrections")
        shown = ["not a fact" if _g(c, "value") is None else _g(c, "value") for c in corrections]
        parts = []
        for c, v in zip(corrections, shown):
            note = _g(c, "note")
            parts.append(f"{_g(c, 'actor')} corrected this to {v} on {_g(c, 'at')[:10]}"
                         + ("" if note is None else f" ({note})"))
        add("correction_conflict", ck,
            discrepancy_id("correction_conflict", ck + "||" + "|".join(_g(c, "correction_id") for c in corrections)),
            sorted(set(shown)), [o["oid"] for o in all_infos[ck]["items"] if o["sid"] == source], [source],
            "; ".join(parts) + ". Settle it: withdraw one with factpull correct --withdraw ID.")

    new_events = []

    def event(did, action, fingerprint, note=None):
        record = {"event_id": _sha16(did + "|" + action + "|" + now), "at": now, "discrepancy_id": did,
                  "action": action, "actor": "rule:detector", "note": note, "value": None,
                  "fingerprint": fingerprint}
        new_events.append(record)
        return record

    discrepancies = []
    detected = set()
    for kind, ck, did, vals, oids, sids, check, fp in found:
        detected.add(did)
        history = list(ev_by.get(did, []))
        last = history[-1] if history else None
        if last is None:
            action = "accepted" if kind == "superseded" else "opened"
            history.append(event(did, action, fp))
            status = "open" if action == "opened" else action
        elif last["action"] == "closed":
            history.append(event(did, "reopened", fp))
            status = "open"
        elif last["action"] in ("resolved", "accepted"):
            saved = last.get("fingerprint")
            if saved is not None and not _fingerprint_matches(saved, fp):
                history.append(event(did, "reopened", fp))
                status = "open"
            else:
                status = last["action"]
        else:
            status = "open"
        opened_at = next((e["at"] for e in reversed(history) if e["action"] in ("opened", "reopened")), None)
        discrepancies.append(Discrepancy(did, kind, ck, status, vals, oids, sids, check, opened_at))

    id_to_key = {discrepancy_id(kind, ck): ck for ck in all_by_key for kind in KINDS}
    for did, history in ev_by.items():
        if did in detected or history[-1]["action"] not in ("opened", "reopened"):
            continue
        ck = id_to_key.get(did)
        if ck in closing_notes:
            note = closing_notes[ck]
        else:
            note = next((closing_notes[k] for k in (key_of(o["fact"]) for o in all_by_key.get(ck, []))
                         if k in closing_notes), "no longer observed")
        event(did, "closed", None, note)

    return Detection(claims, values, discrepancies, new_events)
