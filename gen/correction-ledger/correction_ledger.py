"""Correction ledger: a person's corrections of what sources state."""

import dataclasses
import hashlib
import importlib.util
import json
import os
import re
import shlex
import sys

FILE = "corrections.jsonl"
VERBS = ("source_wrong", "misread", "not_a_fact", "missing")
STATUSES = ("applied", "not_applied", "disputed", "withdrawn")

_FIELDS = ("correction_id", "at", "action", "actor", "note", "verb", "target", "value")

_COLUMNS = (
    ("correction_id", "timestamp_tz" and "string", False, None),
    ("verb", "string", False, list(VERBS)),
    ("actor", "string", False, None),
    ("corrected_at", "timestamp_tz", False, None),
    ("note", "string", True, None),
    ("target", "string", False, None),
    ("source_id", "string", False, None),
    ("stated_value", "string", True, None),
    ("value", "string", True, None),
    ("status", "string", False, list(STATUSES)),
    ("reason", "string", True, None),
)

_NOTE_LABELS = {
    "source_wrong": "source corrected",
    "misread": "misread",
    "not_a_fact": "not a fact",
}


class CorrectionError(Exception):
    pass


@dataclasses.dataclass
class Applied:
    runs: list
    observations: list
    statuses: list
    notes: dict
    disputes: list


# ---------------------------------------------------------------- loading


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen":
        parent = os.path.dirname(d)
        if parent == d:
            return d
        d = parent
    return os.path.dirname(d)


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    d = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(d):
        d = os.path.join(_tool_root(), "gen", slug)
    path = os.path.realpath(os.path.join(d, name + ".py"))
    mod = sys.modules.get(name)
    if mod is not None and getattr(mod, "__file__", None) and os.path.realpath(mod.__file__) == path:
        return mod
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _get(obj, name):
    if isinstance(obj, dict):
        return obj.get(name)
    return getattr(obj, name, None)


def _value(v, fl, dd):
    if isinstance(v, bool):
        v = "true" if v else "false"
    return _get_text(dd.canonical(fl.normalize(str(v))))


def _get_text(v):
    return v


def _ws(text):
    return re.sub(r"\s+", " ", text).casefold()


# ---------------------------------------------------------------- records


def read(ledger_dir):
    path = os.path.join(ledger_dir, FILE)
    if not os.path.exists(path):
        return []
    out = []
    with open(path, encoding="utf-8") as f:
        for n, line in enumerate(f, 1):
            try:
                rec = json.loads(line)
            except ValueError:
                rec = None
            if not isinstance(rec, dict) or any(k not in rec for k in _FIELDS):
                raise CorrectionError(f"{path}: line {n} is not a correction record")
            out.append(rec)
    return out


def append(ledger_dir, records):
    os.makedirs(ledger_dir, exist_ok=True)
    data = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in records)
    with open(os.path.join(ledger_dir, FILE), "a", encoding="utf-8") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def correction_id(target, verb, value, actor):
    text = "correction|" + json.dumps([target, verb, value, actor], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def in_force(records):
    last = {}
    for r in records:
        last[r["correction_id"]] = r
    return [r for r in last.values() if r["action"] == "corrected"]


# ---------------------------------------------------------------- applying


def status_row(record, status, reason):
    target = record["target"]
    return {
        "correction_id": record["correction_id"],
        "verb": record["verb"],
        "actor": record["actor"],
        "corrected_at": record["at"],
        "note": record["note"],
        "target": json.dumps(target, sort_keys=True),
        "source_id": target["source_id"],
        "stated_value": target.get("stated_value"),
        "value": record["value"],
        "status": status,
        "reason": reason,
    }


def _quote_in(texts, target):
    if texts is None:
        return True
    key = (target["source_id"], target["message_id"])
    if key not in texts:
        key = (target["source_id"], None)
    if key not in texts:
        return True
    return _ws(target["quote"]) in _ws(texts[key])


def apply(ledger, current, records, *, texts=None, repo_root="."):
    fl = _load("fact-ledger", repo_root)
    dd = _load("discrepancy-detector", repo_root)
    norm = fl.normalize

    def val(v):
        return _value(v, fl, dd)

    runs = list(_get(ledger, "runs"))
    observations = list(_get(ledger, "observations"))
    active = dd.active_runs(runs, current)
    run_source = {r["run_id"]: r["source_id"] for r in runs}

    obs = []
    for i, o in enumerate(observations):
        f = o["fact"]
        if f["kind"] == "attribute":
            obs.append({
                "i": i,
                "o": o,
                "active": o["run_id"] in active,
                "source": run_source.get(o["run_id"]),
                "mid": o.get("message_id"),
                "quote": f["evidence"]["quote"],
                "name": norm(f["entity_name"]),
                "attr": norm(f["attribute"]),
                "type": norm(f["entity_type"]),
                "value": val(f["value"]),
            })
    act_obs = [x for x in obs if x["active"]]

    def base(x, t):
        return (
            x["source"] == t["source_id"]
            and x["name"] == norm(t["entity_name"])
            and x["attr"] == norm(t["attribute"])
            and (t["entity_type"] is None or x["type"] == norm(t["entity_type"]))
        )

    forced = in_force(records)
    status = {}
    info = {}
    statement_ids = []
    added_runs = []
    added_obs = []

    for r in forced:
        t = r["target"]
        cid = r["correction_id"]
        if t["kind"] == "statement":
            sv = val(t["stated_value"])
            same_msg = [x for x in act_obs if base(x, t) and x["mid"] == t["message_id"]]
            matches = [x for x in same_msg if x["value"] == sv]
            reason = None
            if matches:
                if not any(x["quote"] == t["quote"] for x in matches):
                    reason = "quote_changed"
            elif not same_msg:
                matches = [x for x in act_obs if base(x, t) and x["quote"] == t["quote"] and x["value"] == sv]
                reason = "message_changed"
            info[cid] = {"rec": r, "matches": matches, "reason": reason, "same_msg": same_msg,
                         "key": (t["source_id"], t["message_id"], sv, norm(t["entity_name"]),
                                 norm(t["attribute"]), norm(t["entity_type"]))}
            statement_ids.append(cid)
        elif t["kind"] == "missing":
            if t["source_id"] in current and _quote_in(texts, t):
                rid = "correction:" + cid
                added_runs.append({
                    "run_id": rid,
                    "kind": "correction",
                    "source_id": t["source_id"],
                    "content_hash": current[t["source_id"]],
                    "model": "correction",
                    "prompt_version": "correction",
                    "pass_no": 1,
                    "output_digest": cid,
                    "started_at": r["at"],
                })
                fact = {
                    "kind": "attribute",
                    "entity_type": t["entity_type"],
                    "entity_name": t["entity_name"],
                    "attribute": t["attribute"],
                    "value": r["value"],
                    "value_type": None,
                    "target_type": None,
                    "target_name": None,
                    "relation": None,
                    "evidence": {"source_id": t["source_id"], "quote": t["quote"],
                                 "location": None, "confidence": 1.0},
                    "confidence": 1.0,
                }
                added_obs.append({
                    "observation_id": "correction:" + cid,
                    "run_id": rid,
                    "claim_key": fl.claim_key(fact),
                    "fact": fact,
                    "message_id": t["message_id"],
                    "correction_id": cid,
                    "entered_by": r["actor"],
                })
                status[cid] = ("applied", None)
            else:
                status[cid] = ("not_applied", "statement_gone")

    # group corrections about one statement
    parent = {c: c for c in statement_ids}

    def find(c):
        while parent[c] != c:
            c = parent[c]
        return c

    for a_i, a in enumerate(statement_ids):
        a_idx = {x["i"] for x in info[a]["matches"]}
        for b in statement_ids[a_i + 1:]:
            b_idx = {x["i"] for x in info[b]["matches"]}
            if a_idx & b_idx or info[a]["key"] == info[b]["key"]:
                parent[find(b)] = find(a)

    groups = {}
    for c in statement_ids:
        groups.setdefault(find(c), []).append(c)

    changes = {}
    notes = {}
    disputes = []
    for g in groups.values():
        recs = [info[c]["rec"] for c in g]
        if len({(r["verb"], val(r["value"])) for r in recs}) > 1:
            for c in g:
                status[c] = ("disputed", None)
            ck = None
            for c in g:
                if info[c]["matches"]:
                    ck = info[c]["matches"][0]["o"]["claim_key"]
                    tsrc = info[c]["rec"]["target"]["source_id"]
                    break
            else:
                t0 = recs[0]["target"]
                for x in obs:
                    if base(x, t0) and x["mid"] == t0["message_id"] and x["quote"] == t0["quote"]:
                        ck = x["o"]["claim_key"]
                        tsrc = t0["source_id"]
                        break
            if ck is not None:
                disputes.append({
                    "claim_key": ck,
                    "source_id": tsrc,
                    "corrections": [
                        {"correction_id": r["correction_id"], "actor": r["actor"], "at": r["at"],
                         "note": r["note"], "value": r["value"]}
                        for r in recs
                    ],
                })
            continue
        first = recs[0]
        for c in g:
            d = info[c]
            if d["matches"]:
                status[c] = ("applied", d["reason"])
                for x in d["matches"]:
                    changes[x["i"]] = first
                    notes[x["o"]["claim_key"]] = _NOTE_LABELS[first["verb"]] + ": " + first["correction_id"]
            else:
                cv = val(d["rec"]["value"])
                if any(x["value"] == cv for x in d["same_msg"]):
                    why = "source_now_agrees"
                elif d["same_msg"]:
                    why = "source_now_states " + d["same_msg"][0]["value"]
                else:
                    why = "statement_gone"
                status[c] = ("not_applied", why)

    out_obs = []
    for i, o in enumerate(observations):
        r = changes.get(i)
        if r is None:
            out_obs.append(o)
        elif r["verb"] != "not_a_fact":
            f = dict(o["fact"])
            f["value"] = r["value"]
            n = dict(o)
            n["fact"] = f
            n["stated_value"] = o["fact"]["value"]
            n["correction_id"] = r["correction_id"]
            out_obs.append(n)
    out_obs.extend(added_obs)

    last = {}
    last_corrected = {}
    for r in records:
        last[r["correction_id"]] = r
        if r["action"] == "corrected":
            last_corrected[r["correction_id"]] = r
    statuses = []
    for cid, r in last.items():
        rc = last_corrected[cid]
        if rc["target"]["kind"] == "cell":
            continue
        if r["action"] == "withdrawn":
            statuses.append(status_row(rc, "withdrawn", None))
        else:
            st, reason = status[cid]
            statuses.append(status_row(rc, st, reason))

    return Applied(runs=runs + added_runs, observations=out_obs, statuses=statuses,
                   notes=notes, disputes=disputes)


# ---------------------------------------------------------------- uncovered readings


def _span(loc):
    m = re.fullmatch(r"chars (\d+)-(\d+)", str(loc))
    return (int(m.group(1)), int(m.group(2))) if m else None


def _same_words(a, b):
    qa, qb = a.get("quote"), b.get("quote")
    if qa is not None and qb is not None:
        wa, wb = _ws(qa), _ws(qb)
        if wa in wb or wb in wa:
            return True
    sa, sb = _span(a.get("location")), _span(b.get("location"))
    return sa is not None and sb is not None and sa[0] < sb[1] and sb[0] < sa[1]


def _command(oid, r):
    parts = ["factpull correct --id", oid]
    if r["verb"] != "not_a_fact":
        parts.append(shlex.quote(str(r["value"])))
    parts.append("--" + r["verb"].replace("_", "-"))
    note = r["note"]
    if any(ch in note for ch in ('"', "\\", "$", "`", "\n", "\r")):
        parts.append("--note " + shlex.quote(note))
    else:
        parts.append('--note "' + note + '"')
    return " ".join(parts)


def uncovered(ledger_dir, observations, current, *, repo_root="."):
    fl = _load("fact-ledger", repo_root)
    dd = _load("discrepancy-detector", repo_root)
    led = fl.read(ledger_dir)
    active = dd.active_runs(_get(led, "runs"), current)
    rows = [o for o in observations if o["run_id"] in active]
    forced = {r["correction_id"]: r for r in in_force(read(ledger_dir))}
    out = []
    seen = set()
    for c in rows:
        r = forced.get(c.get("correction_id"))
        if r is None:
            continue
        stated = _value(c["stated_value"], fl, dd)
        for o in rows:
            key = (r["correction_id"], o["observation_id"])
            if (
                not o.get("correction_id")
                and o["kind"] == "attribute"
                and o["source_id"] == c["source_id"]
                and o["message_id"] == c["message_id"]
                and _value(o["value"], fl, dd) == stated
                and ((c["message_id"] is not None and o["claim_key"] == c["claim_key"]) or _same_words(c, o))
                and key not in seen
            ):
                seen.add(key)
                command = _command(o["observation_id"], r)
                out.append({
                    "correction_id": r["correction_id"],
                    "observation_id": o["observation_id"],
                    "source_id": o["source_id"],
                    "entity_type": o["entity_type"],
                    "entity_name": o["entity_name"],
                    "attribute": o["attribute"],
                    "value": o["value"],
                    "message": (
                        f"correction {r['correction_id']} doesn't cover it: another reading in the same "
                        f"message states {o['value']}: {o['entity_type']} \"{o['entity_name']}\" "
                        f"{o['attribute']}. Run: {command}"
                    ),
                    "command": command,
                })
    return out


# ---------------------------------------------------------------- the correction table


def entity_type(*, name="correction", repo_root="."):
    fr = _load("fp-records", repo_root)
    fields = [
        fr.Field(name=n, type=t, nullable=nullable, accepted_values=None if av is None else list(av))
        for n, t, nullable, av in _COLUMNS
    ]
    return fr.EntityType(name=name, description=None, primary_key=["correction_id"],
                         fields=fields, source_ids=[])


def batch(rows, *, name="correction", repo_root="."):
    rl = _load("record-loader", repo_root)
    columns = [c[0] for c in _COLUMNS]
    return rl.RowBatch(
        entity=name,
        columns=columns,
        types=[c[1] for c in _COLUMNS],
        rows=[[None if row[c] is None else str(row[c]) for c in columns] for row in rows],
        provenance=[],
    )
