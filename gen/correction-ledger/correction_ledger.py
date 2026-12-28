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

_FIELDS = {"correction_id", "at", "action", "actor", "note", "verb", "target", "value"}

_TABLE = [
    ("correction_id", "string", False, None),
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
]

_NOTE_PREFIX = {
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


def _get(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


def _tool_root():
    d = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(d) != "gen" and os.path.dirname(d) != d:
        d = os.path.dirname(d)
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


# ---------------------------------------------------------------- records


def read(ledger_dir):
    path = os.path.join(ledger_dir, FILE)
    if not os.path.exists(path):
        return []
    records = []
    with open(path, encoding="utf-8") as f:
        for i, line in enumerate(f, 1):
            try:
                rec = json.loads(line)
            except ValueError:
                rec = None
            if not isinstance(rec, dict) or not _FIELDS <= rec.keys():
                raise CorrectionError(f"{path}: line {i}: not a correction record")
            records.append(rec)
    return records


def append(ledger_dir, records):
    os.makedirs(ledger_dir, exist_ok=True)
    text = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in records)
    with open(os.path.join(ledger_dir, FILE), "a", encoding="utf-8") as f:
        f.write(text)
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


# ---------------------------------------------------------------- applying


def apply(ledger, current, records, *, repo_root="."):
    fl = _load("fact-ledger", repo_root)
    dd = _load("discrepancy-detector", repo_root)
    norm = fl.normalize

    def val(v):
        return dd.canonical(norm(str(v)))

    runs = list(_get(ledger, "runs"))
    observations = list(_get(ledger, "observations"))
    active_ids = dd.active_runs(runs, current)
    source_of = {r["run_id"]: r["source_id"] for r in runs}
    active = [i for i, o in enumerate(observations) if o["run_id"] in active_ids]

    def place(o, t, msg=True, quote=True):
        f = o["fact"]
        return (
            f["kind"] == "attribute"
            and source_of.get(o["run_id"]) == t["source_id"]
            and (not msg or o.get("message_id") == t["message_id"])
            and (not quote or f["evidence"]["quote"] == t["quote"])
            and norm(f["entity_name"]) == norm(t["entity_name"])
            and norm(f["attribute"]) == norm(t["attribute"])
            and (t["entity_type"] is None or norm(f["entity_type"]) == norm(t["entity_type"]))
        )

    order = []
    last = {}
    last_corr = {}
    for r in records:
        cid = r["correction_id"]
        if cid not in last:
            order.append(cid)
        last[cid] = r
        if r["action"] == "corrected":
            last_corr[cid] = r

    status = {}
    match = {}
    reason = {}
    stmts = []
    added_runs = []
    added_obs = []

    for cid in order:
        r = last[cid]
        t = last_corr[cid]["target"]
        if t["kind"] == "cell":
            continue
        if r["action"] == "withdrawn":
            status[cid] = ("withdrawn", None)
            continue
        if t["kind"] == "missing":
            src = t["source_id"]
            if src in current:
                run_id = "correction:" + cid
                added_runs.append({
                    "run_id": run_id,
                    "kind": "correction",
                    "source_id": src,
                    "content_hash": current[src],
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
                    "confidence": 1.0,
                    "evidence": {
                        "source_id": src,
                        "quote": t["quote"],
                        "location": None,
                        "confidence": 1.0,
                    },
                }
                added_obs.append({
                    "observation_id": "correction:" + cid,
                    "run_id": run_id,
                    "claim_key": fl.claim_key(fact),
                    "fact": fact,
                    "message_id": t["message_id"],
                    "correction_id": cid,
                    "entered_by": r["actor"],
                })
                status[cid] = ("applied", None)
            else:
                status[cid] = ("not_applied", "statement_gone")
            continue
        sv = val(t["stated_value"])
        ms = [i for i in active
              if val(observations[i]["fact"]["value"]) == sv and place(observations[i], t, quote=False)]
        rs = None if any(observations[i]["fact"]["evidence"]["quote"] == t["quote"] for i in ms) else "quote_changed"
        if not ms and not any(place(observations[i], t, quote=False) for i in active):
            ms = [i for i in active
                  if val(observations[i]["fact"]["value"]) == sv and place(observations[i], t, msg=False)]
            rs = "message_changed"
        match[cid] = ms
        reason[cid] = rs
        stmts.append(cid)

    def same_target(a, b):
        ta = last[a]["target"]
        tb = last[b]["target"]
        return (
            ta["source_id"] == tb["source_id"]
            and ta["message_id"] == tb["message_id"]
            and val(ta["stated_value"]) == val(tb["stated_value"])
            and norm(ta["entity_name"]) == norm(tb["entity_name"])
            and norm(ta["attribute"]) == norm(tb["attribute"])
            and norm(ta["entity_type"]) == norm(tb["entity_type"])
        )

    parent = {c: c for c in stmts}

    def find(c):
        while parent[c] != c:
            c = parent[c]
        return c

    for ai, a in enumerate(stmts):
        for b in stmts[ai + 1:]:
            if set(match[a]) & set(match[b]) or same_target(a, b):
                parent[find(b)] = find(a)

    groups = {}
    for c in stmts:
        groups.setdefault(find(c), []).append(c)

    def not_applied_reason(cid):
        t = last[cid]["target"]
        near = [observations[i] for i in active if place(observations[i], t, quote=False)]
        want = val(last[cid]["value"])
        if any(val(o["fact"]["value"]) == want for o in near):
            return "source_now_agrees"
        if near:
            return "source_now_states " + val(near[0]["fact"]["value"])
        return "statement_gone"

    notes = {}
    disputes = []
    changed = {}
    drop = set()

    for g in groups.values():
        recs = [last[c] for c in g]
        if len({r["verb"] for r in recs}) > 1 or len({val(r["value"]) for r in recs}) > 1:
            for c in g:
                status[c] = ("disputed", None)
            key = None
            for c in g:
                if match[c]:
                    key = observations[match[c][0]]["claim_key"]
                    break
            else:
                t0 = recs[0]["target"]
                for o in observations:
                    if place(o, t0):
                        key = o["claim_key"]
                        break
            if key is not None:
                disputes.append({
                    "claim_key": key,
                    "source_id": recs[0]["target"]["source_id"],
                    "corrections": [
                        {"correction_id": r["correction_id"], "actor": r["actor"], "at": r["at"],
                         "note": r["note"], "value": r["value"]}
                        for r in recs
                    ],
                })
            continue
        first = recs[0]
        fid = first["correction_id"]
        note = _NOTE_PREFIX[first["verb"]] + ": " + fid
        for c in g:
            if not match[c]:
                status[c] = ("not_applied", not_applied_reason(c))
                continue
            status[c] = ("applied", reason[c])
            for i in match[c]:
                o = observations[i]
                notes[o["claim_key"]] = note
                if first["verb"] == "not_a_fact":
                    drop.add(i)
                else:
                    fact = dict(o["fact"])
                    fact["value"] = first["value"]
                    new = dict(o)
                    new["fact"] = fact
                    new["stated_value"] = o["fact"]["value"]
                    new["correction_id"] = fid
                    changed[i] = new

    out_obs = [changed.get(i, o) for i, o in enumerate(observations) if i not in drop] + added_obs
    statuses = [status_row(last_corr[c], *status[c]) for c in order if c in status]
    return Applied(
        runs=runs + added_runs,
        observations=out_obs,
        statuses=statuses,
        notes=notes,
        disputes=disputes,
    )


# ---------------------------------------------------------------- uncovered readings

_CHARS = re.compile(r"chars (\d+)-(\d+)")
_SPECIAL = ('"', "\\", "$", "`", "\n", "\r")


def _squash(text):
    return re.sub(r"\s+", " ", text or "").casefold()


def _same_words(a, b):
    qa = _squash(a.get("quote"))
    qb = _squash(b.get("quote"))
    if qa in qb or qb in qa:
        return True
    ma = _CHARS.fullmatch(a.get("location") or "")
    mb = _CHARS.fullmatch(b.get("location") or "")
    return bool(ma and mb and max(int(ma[1]), int(mb[1])) < min(int(ma[2]), int(mb[2])))


def uncovered(ledger_dir, observations, current, *, repo_root="."):
    fl = _load("fact-ledger", repo_root)
    dd = _load("discrepancy-detector", repo_root)

    def val(v):
        return dd.canonical(fl.normalize(str(v)))

    led = fl.read(ledger_dir)
    active = dd.active_runs(_get(led, "runs"), current)
    cur = [o for o in observations if o["run_id"] in active]
    force = {r["correction_id"]: r for r in in_force(read(ledger_dir))}
    seen = set()
    out = []
    for c in cur:
        cid = c.get("correction_id")
        if cid not in force:
            continue
        r = force[cid]
        for o in cur:
            if (
                o.get("correction_id") is None
                and o["kind"] == "attribute"
                and o["source_id"] == c["source_id"]
                and o["message_id"] == c["message_id"]
                and val(o["value"]) == val(c["stated_value"])
                and ((c["message_id"] is not None and o["claim_key"] == c["claim_key"]) or _same_words(c, o))
                and (cid, o["observation_id"]) not in seen
            ):
                seen.add((cid, o["observation_id"]))
                parts = ["factpull correct --id", o["observation_id"]]
                if r["verb"] != "not_a_fact":
                    parts.append(shlex.quote(str(r["value"])))
                parts.append("--" + r["verb"].replace("_", "-"))
                note = r["note"]
                if any(ch in note for ch in _SPECIAL):
                    parts.append("--note " + shlex.quote(note))
                else:
                    parts.append('--note "' + note + '"')
                command = " ".join(parts)
                message = (
                    f"correction {cid} doesn't cover it: another reading in the same message states "
                    f"{o['value']}: {o['entity_type']} \"{o['entity_name']}\" {o['attribute']}. Run: {command}"
                )
                out.append({
                    "correction_id": cid,
                    "observation_id": o["observation_id"],
                    "source_id": o["source_id"],
                    "entity_type": o["entity_type"],
                    "entity_name": o["entity_name"],
                    "attribute": o["attribute"],
                    "value": o["value"],
                    "message": message,
                    "command": command,
                })
    return out


# ---------------------------------------------------------------- correction table


def entity_type(*, name="correction", repo_root="."):
    fp = _load("fp-records", repo_root)
    return fp.EntityType(
        name=name,
        description=None,
        primary_key=["correction_id"],
        fields=[fp.Field(name=n, type=ty, nullable=nl, accepted_values=av) for n, ty, nl, av in _TABLE],
        source_ids=[],
    )


def batch(rows, *, name="correction", repo_root="."):
    rl = _load("record-loader", repo_root)
    columns = [n for n, _, _, _ in _TABLE]
    return rl.RowBatch(
        entity=name,
        columns=columns,
        types=[ty for _, ty, _, _ in _TABLE],
        rows=[[None if row[c] is None else str(row[c]) for c in columns] for row in rows],
        provenance=[],
    )
