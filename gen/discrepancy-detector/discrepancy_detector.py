"""Discrepancy detector: finds where the facts in the ledger disagree."""
import datetime
import hashlib
import importlib.util
import os
import re
import sys
from collections import Counter
from dataclasses import dataclass

KINDS = ("unstable", "value_conflict", "superseded", "low_support", "dropped", "contradiction", "cross_source")

MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "jun": 6, "jul": 7, "aug": 8,
    "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12,
}

_MULTIPLIERS = {"k", "m", "mm", "b", "bn", "mn"}
_M = r"([^\W\d_]+)\.?"
_D = r"([0-9]{1,2})(?:st|nd|rd|th)?"
_Y = r"([0-9]{4})"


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


def _get(obj, key, default=None):
    if isinstance(obj, dict):
        return obj.get(key, default)
    return getattr(obj, key, default)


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
    sub = os.path.join("gen", "fact-ledger")
    d = os.path.join(repo_root, sub)
    if not os.path.isdir(d):
        d = os.path.join(_tool_root(), sub)
    path = os.path.realpath(os.path.join(d, "fact_ledger.py"))
    mod = sys.modules.get("fact_ledger")
    if mod is not None and getattr(mod, "__file__", None) and os.path.realpath(mod.__file__) == path:
        return mod
    spec = importlib.util.spec_from_file_location("fact_ledger", path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["fact_ledger"] = mod
    spec.loader.exec_module(mod)
    return mod


def _is_date(year, month, day):
    try:
        datetime.date(int(year), month, day)
    except ValueError:
        return False
    return True


def canonical(text):
    m = re.fullmatch(r"([0-9]{4})([-/])([0-9]{1,2})\2([0-9]{1,2})", text)
    if m and _is_date(m[1], int(m[3]), int(m[4])):
        return f"{m[1]}-{int(m[3]):02d}-{int(m[4]):02d}"
    m = re.fullmatch(r"([0-9]{4})-([0-9]{1,2})", text)
    if m and _is_date(m[1], int(m[2]), 1):
        return f"{m[1]}-{int(m[2]):02d}"
    for pat, mi, di, yi in ((rf"{_M} {_D},? {_Y}", 1, 2, 3), (rf"{_D} {_M},? {_Y}", 2, 1, 3)):
        m = re.fullmatch(pat, text)
        if m and m[mi] in MONTHS and _is_date(m[yi], MONTHS[m[mi]], int(m[di])):
            return f"{m[yi]}-{MONTHS[m[mi]]:02d}-{int(m[di]):02d}"
    m = re.fullmatch(rf"{_M},? {_Y}", text)
    if m and m[1] in MONTHS and _is_date(m[2], MONTHS[m[1]], 1):
        return f"{m[2]}-{MONTHS[m[1]]:02d}"
    m = re.fullmatch(r"(-?[0-9]+(?:\.[0-9]+)?) ?([^\W\d_]+|%)", text)
    if m and m[2] not in _MULTIPLIERS:
        return f"{m[1]} {m[2]}"
    return text


def _majority(values):
    counts = Counter(values)
    return min(counts, key=lambda v: (-counts[v], v))


def _label(c):
    text = f'{c.entity_type} "{c.entity_name}"'
    if c.kind == "attribute":
        text += f": {c.subject} = {c.current_value}"
    elif c.kind == "relationship":
        text += f' {c.subject} "{c.target_name}"'
    return text


def detect(ledger, current, *, now, contradictions=(), cross_source=(), judgments=None, repo_root="."):
    fl = _load_fact_ledger(repo_root)
    norm = fl.normalize
    ckey = fl.claim_key
    runs = list(_get(ledger, "runs"))
    observations = list(_get(ledger, "observations"))
    events = list(_get(ledger, "events"))
    if judgments is None:
        judgments = {}

    run_index = {r["run_id"]: i for i, r in enumerate(runs)}
    run_by_id = {r["run_id"]: r for r in runs}

    def latest(rs):
        return max(rs, key=lambda r: (r["started_at"], run_index[r["run_id"]]))

    def same_setup(r, top):
        return (r["model"], r["prompt_version"]) == (top["model"], top["prompt_version"])

    active_runs = {}
    for s, h in current.items():
        cands = [r for r in runs if r["source_id"] == s and r["content_hash"] == h]
        if cands:
            top = latest(cands)
            active_runs[s] = [r["run_id"] for r in cands if same_setup(r, top)]
    active_ids = {rid for ids in active_runs.values() for rid in ids}

    def entity_key(etype, ename):
        return ckey({"kind": "entity", "entity_type": etype, "entity_name": ename})

    def value_of(f):
        if f["kind"] == "attribute":
            v = f["value"]
            if isinstance(v, bool):
                v = "true" if v else "false"
            return canonical(norm(str(v)))
        return "true"

    infos = []
    for i, o in enumerate(observations):
        f = o["fact"]
        run = run_by_id[o["run_id"]]
        ev = f["evidence"]
        loc = ev.get("location") or {}
        st = loc.get("start")
        tkey = None
        if f["kind"] == "relationship":
            tkey = o.get("target_key") or entity_key(f["target_type"], f["target_name"])
        infos.append({
            "i": i, "oid": o["observation_id"], "key": o["claim_key"], "fact": f,
            "kind": f["kind"], "run_id": o["run_id"], "source": run["source_id"],
            "started": run["started_at"], "active": o["run_id"] in active_ids,
            "skey": o.get("entity_key") or entity_key(f["entity_type"], f["entity_name"]),
            "tkey": tkey, "value": value_of(f), "start": -1 if st is None else st,
            "quote": ev.get("quote"), "confidence": ev.get("confidence"),
        })

    retired = {x["tkey"] for x in infos
               if x["active"] and x["kind"] == "relationship" and norm(x["fact"]["relation"]) == "supersedes"}

    all_by_key = {}
    claim_obs = {}
    for x in infos:
        all_by_key.setdefault(x["key"], []).append(x)
        if x["active"]:
            claim_obs.setdefault(x["key"], []).append(x)

    def standing(lst):
        def pick(cands):
            best = {}
            for x in cands:
                if x["run_id"] not in best or x["start"] >= best[x["run_id"]]["start"]:
                    best[x["run_id"]] = x
            return [x["value"] for x in best.values()]
        return pick([x for x in lst if x["skey"] not in retired] or lst)

    def group_runs(lst):
        return {rid for s in {x["source"] for x in lst} for rid in active_runs.get(s, ())}

    def seen(k):
        started = [x["started"] for x in all_by_key[k]]
        return min(started), max(started)

    def subject_of(f):
        if f["kind"] == "attribute":
            return f["attribute"]
        if f["kind"] == "relationship":
            return f["relation"]
        return None

    data = {}
    for k, lst in claim_obs.items():
        support = len({x["run_id"] for x in lst})
        nruns = len(group_runs(lst))
        data[k] = {
            "support": support, "runs": nruns,
            "U": nruns >= 2 and 0 < support < nruns,
            "standing": standing(lst),
            "values": sorted({x["value"] for x in lst}),
        }

    # last event per discrepancy id, latest opened/reopened time
    last = {}
    opened_at = {}
    for e in events:
        last[e["discrepancy_id"]] = e
        if e["action"] in ("opened", "reopened"):
            opened_at[e["discrepancy_id"]] = e["at"]

    def transition(did, kind, fp):
        e = last.get(did)
        if e is None:
            action = "accepted" if kind == "superseded" else "opened"
            return ("accepted" if action == "accepted" else "open"), action
        act = e["action"]
        if act == "closed":
            return "open", "reopened"
        if act in ("resolved", "accepted"):
            if e["fingerprint"] is not None and e["fingerprint"] != fp:
                return "open", "reopened"
            return act, None
        return "open", None

    def mk(kind, key, values, olist, check, id_key=None, extra_sources=()):
        olist = sorted(olist, key=lambda x: x["i"])
        return {
            "kind": kind, "claim_key": key,
            "did": discrepancy_id(kind, key if id_key is None else id_key),
            "values": values, "obs": [x["oid"] for x in olist],
            "src": sorted({x["source"] for x in olist} | set(extra_sources)),
            "check": check,
        }

    def verdict(k):
        return _get(judgments.get(k), "verdict")

    claims = {}
    pending = []
    for k, lst in claim_obs.items():
        d = data[k]
        first = lst[0]
        f = first["fact"]
        kind = f["kind"]
        subject = subject_of(f)
        values = d["values"]
        q, s = first["quote"], first["source"]
        found = []
        echo = kind != "entity" and (
            (first["skey"] in data and data[first["skey"]]["U"])
            or (kind == "relationship" and first["tkey"] in data and data[first["tkey"]]["U"]))
        if d["U"] and not echo:
            found.append(mk("unstable", k, values, lst,
                            f'Seen in {d["support"]} of {d["runs"]} passes. Re-read "{q}" in {s} '
                            f'and confirm or reject: {f["entity_type"]} "{f["entity_name"]}".'))
        stand = set(d["standing"])
        vc = None
        if kind == "attribute" and len(stand) >= 2 and verdict(k) not in ("same", "different"):
            vc = mk("value_conflict", k, values, lst,
                    f'Values differ: {" / ".join(values)}. Check the quoted evidence and resolve to one value.')
            found.append(vc)
        if kind == "relationship" and norm(subject) == "supersedes":
            found.append(mk("superseded", k, values, lst,
                            f'"{f["entity_name"]}" replaces "{f["target_name"]}". '
                            f'Confirm the earlier decision no longer holds.'))
        elif kind == "attribute" and len(values) >= 2 and len(stand) == 1:
            sv = d["standing"][0]
            others = " / ".join(v for v in values if v != sv)
            found.append(mk("superseded", k, values, lst,
                            f"{subject} changed to {sv}; earlier {others}. Confirm the earlier value no longer holds."))
        if not d["U"] and len(lst) == 1 and first["confidence"] < 0.7:
            found.append(mk("low_support", k, values, lst,
                            f'One weak sighting (confidence {str(first["confidence"])}). Confirm "{q}" in {s}.'))
        pending.extend(found)

        j = judgments.get(k)
        if vc is not None and transition(vc["did"], "value_conflict", "|".join(vc["values"]))[0] == "resolved":
            cur = last[vc["did"]]["value"]
        elif verdict(k) == "same" and _get(j, "value") is not None:
            cur = canonical(norm(_get(j, "value")))
        else:
            cur = _majority(d["standing"])
        fs, ls = seen(k)
        claims[k] = Claim(k, kind, f["entity_type"], f["entity_name"], subject, f.get("target_name"),
                          cur, d["support"], d["runs"], fs, ls)

    # dropped claims
    dropped_runs = {}
    for s in active_runs:
        old = [r for r in runs if r["source_id"] == s and r["content_hash"] != current[s]]
        if old:
            p = latest(old)
            prev = [r["run_id"] for r in runs
                    if r["source_id"] == s and r["content_hash"] == p["content_hash"] and same_setup(r, p)]
            keysets = [{x["key"] for x in infos if x["run_id"] == rid} for rid in prev]
            for k in set.intersection(*keysets) - set(claim_obs):
                dropped_runs.setdefault(k, set()).update(prev)
    drop_obs = {}
    for x in infos:
        if x["key"] in dropped_runs and x["run_id"] in dropped_runs[x["key"]]:
            drop_obs.setdefault(x["key"], []).append(x)

    dropped_pending = []
    for k, lst in drop_obs.items():
        first = lst[0]
        f = first["fact"]
        fs, ls = seen(k)
        claims[k] = Claim(k, f["kind"], f["entity_type"], f["entity_name"], subject_of(f), f.get("target_name"),
                          _majority([x["value"] for x in lst]), 0, len(group_runs(lst)), fs, ls)
        if f["kind"] != "entity" and (first["skey"] in drop_obs or first["tkey"] in drop_obs):
            continue
        dropped_pending.append(mk("dropped", k, sorted({x["value"] for x in lst}), lst,
                                  f'Seen in every pass of the previous version of {first["source"]} but in none '
                                  f'of the current one. Check whether "{first["quote"]}" was removed or missed.'))
    pending.extend(dropped_pending)

    first_of = {k: (claim_obs.get(k) or drop_obs[k])[0] for k in claims}
    subj = {k: x["skey"] for k, x in first_of.items()}
    order = {k: i for i, k in enumerate(claims)}

    # contradictions
    seen_pairs = set()
    groups = {}
    for pos, (a, b) in enumerate(contradictions):
        if a not in claims or b not in claims or a == b:
            continue
        pk = frozenset((a, b))
        if pk in seen_pairs:
            continue
        seen_pairs.add(pk)
        sa, sb = subj[a], subj[b]
        if any(x["skey"] == sb for x in claim_obs.get(a, ())) or any(x["skey"] == sa for x in claim_obs.get(b, ())):
            continue
        if sa in retired or sb in retired:
            continue
        g = frozenset((sa, sb))
        n = (claims[a].kind == "attribute") + (claims[b].kind == "attribute")
        if g not in groups or n > groups[g][3]:
            groups[g] = (pos, a, b, n)
    for _, a, b, _ in sorted(groups.values()):
        first, second = sorted((a, b), key=order.get)
        la, lb = _label(claims[first]), _label(claims[second])
        pending.append(mk("contradiction", first, sorted([la, lb]),
                          claim_obs.get(first, []) + claim_obs.get(second, []),
                          f"These claims disagree: {la} / {lb}. Check which one holds now.",
                          id_key=first + "||" + second))

    # cross-source findings
    findings = list(cross_source)
    given = set()
    for fd in findings:
        k = _get(fd, "claim_key")
        if k not in claims:
            continue
        sid, ent, row = _get(fd, "source_id"), _get(fd, "entity"), _get(fd, "row")
        col, val = _get(fd, "column"), _get(fd, "value")
        id_key = k + "||" + sid + "#" + ent + ":" + str(row)
        did = discrepancy_id("cross_source", id_key)
        if did in given:
            continue
        if claims[k].kind == "entity" and any(
                _get(g, "claim_key") in claims and claims[_get(g, "claim_key")].kind == "attribute"
                and subj[_get(g, "claim_key")] == subj[k]
                and (_get(g, "source_id"), _get(g, "entity"), _get(g, "row")) == (sid, ent, row)
                for g in findings):
            continue
        given.add(did)
        label = _label(claims[k])
        pending.append(mk("cross_source", k, sorted([label, f"{ent} row {row}: {col} = {val}"]),
                          claim_obs.get(k, []),
                          f'The conversations say {label}; {sid} row {row} has {col} = "{val}". '
                          f"Check which is right and correct the other.",
                          id_key=id_key, extra_sources=(sid,)))

    # status and audit events
    new_events = []

    def add_event(did, action, fp, note=None):
        new_events.append({
            "event_id": _h(did + "|" + action + "|" + now), "at": now, "discrepancy_id": did,
            "action": action, "actor": "rule:detector", "note": note, "value": None, "fingerprint": fp,
        })

    discrepancies = []
    detected = set()
    for d in pending:
        did = d["did"]
        fp = "|".join(d["values"])
        status, action = transition(did, d["kind"], fp)
        if action is not None:
            add_event(did, action, fp)
            if action != "accepted":
                opened_at[did] = now
        detected.add(did)
        discrepancies.append(Discrepancy(did, d["kind"], d["claim_key"], status, d["values"], d["obs"],
                                         d["src"], d["check"], opened_at.get(did)))
    for did, e in last.items():
        if e["action"] in ("opened", "reopened") and did not in detected:
            add_event(did, "closed", None, "no longer observed")

    cvals = {}
    for x in infos:
        if x["key"] in claims:
            cvals.setdefault((x["key"], x["value"]), []).append(x["started"])
    values_out = [ClaimValue(k, v, len(st), min(st), max(st)) for (k, v), st in cvals.items()]

    return Detection(list(claims.values()), values_out, discrepancies, new_events)
