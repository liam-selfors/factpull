"""Correction ledger: a person's corrections of what sources state."""

import dataclasses
import hashlib
import importlib.util
import json
import os
import shlex
import sys

FILE = "corrections.jsonl"
VERBS = ("source_wrong", "misread", "not_a_fact", "missing")
STATUSES = ("applied", "not_applied", "disputed", "withdrawn")

_FIELDS = ("correction_id", "at", "action", "actor", "note", "verb", "target", "value")

_NOTE_PREFIX = {
    "source_wrong": "source corrected",
    "misread": "misread",
    "not_a_fact": "not a fact",
}

# (name, type, nullable, accepted_values)
_COLUMNS = (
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
)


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
    path = os.path.join(d, name + ".py")
    existing = sys.modules.get(name)
    if existing is not None and os.path.realpath(
        getattr(existing, "__file__", "") or ""
    ) == os.path.realpath(path):
        return existing
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _get(obj, key):
    if isinstance(obj, dict):
        return obj[key]
    return getattr(obj, key)


def _valuer(fl, dd):
    def value(v):
        if isinstance(v, bool):
            v = "true" if v else "false"
        return dd.canonical(fl.normalize(str(v)))

    return value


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
    data = "".join(
        json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in records
    )
    with open(os.path.join(ledger_dir, FILE), "a", encoding="utf-8", newline="") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def correction_id(target, verb, value, actor):
    text = "correction|" + json.dumps(
        [target, verb, value, actor], sort_keys=True, ensure_ascii=False
    )
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def in_force(records):
    last = {}
    for r in records:
        last[r["correction_id"]] = r
    return [r for r in last.values() if r["action"] == "corrected"]


# ---------------------------------------------------------------- applying


def status_row(record, status, reason):
    t = record["target"]
    return {
        "correction_id": record["correction_id"],
        "verb": record["verb"],
        "actor": record["actor"],
        "corrected_at": record["at"],
        "note": record["note"],
        "target": json.dumps(t, sort_keys=True),
        "source_id": t["source_id"],
        "stated_value": t.get("stated_value"),
        "value": record["value"],
        "status": status,
        "reason": reason,
    }


def apply(ledger, current, records, *, repo_root="."):
    fl = _load("fact-ledger", repo_root)
    dd = _load("discrepancy-detector", repo_root)
    V = _valuer(fl, dd)
    norm = fl.normalize

    runs = list(_get(ledger, "runs"))
    obs = list(_get(ledger, "observations"))
    source = {r["run_id"]: r["source_id"] for r in runs}
    active = dd.active_runs(runs, current)
    act = [i for i, o in enumerate(obs) if o["run_id"] in active]

    def reads(o, t, quote=True, message=True):
        f = o["fact"]
        return (
            f["kind"] == "attribute"
            and source[o["run_id"]] == t["source_id"]
            and (not message or o["message_id"] == t["message_id"])
            and (not quote or f["evidence"]["quote"] == t["quote"])
            and norm(f["entity_name"]) == norm(t["entity_name"])
            and norm(f["attribute"]) == norm(t["attribute"])
            and (
                t["entity_type"] is None
                or norm(f["entity_type"]) == norm(t["entity_type"])
            )
        )

    def ov(i):
        return V(obs[i]["fact"]["value"])

    def not_applied_reason(r):
        t = r["target"]
        seen = [ov(i) for i in act if reads(obs[i], t, quote=False)]
        if V(r["value"]) in seen:
            return "source_now_agrees"
        if seen:
            return "source_now_states " + seen[0]
        return "statement_gone"

    last = {}
    last_corr = {}
    for r in records:
        last[r["correction_id"]] = r
        if r["action"] == "corrected":
            last_corr[r["correction_id"]] = r

    status = {}
    stmts = []
    added_runs = []
    added_obs = []
    for r in in_force(records):
        t = r["target"]
        cid = r["correction_id"]
        if t["kind"] == "statement":
            stated = V(t["stated_value"])
            m = [i for i in act if reads(obs[i], t, quote=False) and ov(i) == stated]
            reason = (
                None
                if any(obs[i]["fact"]["evidence"]["quote"] == t["quote"] for i in m)
                else "quote_changed"
            )
            if not m and not any(reads(obs[i], t, quote=False) for i in act):
                m = [
                    i
                    for i in act
                    if reads(obs[i], t, message=False) and ov(i) == stated
                ]
                reason = "message_changed"
            stmts.append((r, m, reason))
        elif t["kind"] == "missing":
            if t["source_id"] in current:
                rid = "correction:" + cid
                added_runs.append(
                    {
                        "run_id": rid,
                        "kind": "correction",
                        "source_id": t["source_id"],
                        "content_hash": current[t["source_id"]],
                        "model": None,
                        "prompt_version": None,
                        "pass_no": 1,
                        "output_digest": None,
                        "started_at": r["at"],
                    }
                )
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
                    "evidence": {
                        "source_id": t["source_id"],
                        "location": None,
                        "quote": t["quote"],
                        "confidence": 1.0,
                    },
                }
                added_obs.append(
                    {
                        "observation_id": rid,
                        "run_id": rid,
                        "claim_key": fl.claim_key(fact),
                        "fact": fact,
                        "message_id": t["message_id"],
                        "correction_id": cid,
                        "entered_by": r["actor"],
                    }
                )
                status[cid] = ("applied", None)
            else:
                status[cid] = ("not_applied", "statement_gone")

    def tkey(t):
        return (
            t["source_id"],
            t["message_id"],
            V(t["stated_value"]),
            norm(t["entity_name"]),
            norm(t["attribute"]),
            norm(t["entity_type"]),
        )

    parent = list(range(len(stmts)))

    def find(x):
        while parent[x] != x:
            x = parent[x]
        return x

    for a in range(len(stmts)):
        for b in range(a):
            if set(stmts[a][1]) & set(stmts[b][1]) or tkey(
                stmts[a][0]["target"]
            ) == tkey(stmts[b][0]["target"]):
                parent[find(a)] = find(b)

    groups = {}
    for a in range(len(stmts)):
        groups.setdefault(find(a), []).append(stmts[a])

    changed = {}
    removed = set()
    notes = {}
    disputes = []
    for g in groups.values():
        if (
            len({r["verb"] for r, _, _ in g}) > 1
            or len({V(r["value"]) for r, _, _ in g}) > 1
        ):
            for r, _, _ in g:
                status[r["correction_id"]] = ("disputed", None)
            picked = next(((r, m[0]) for r, m, _ in g if m), None)
            if picked is None:
                first = g[0][0]
                picked = next(
                    (
                        (first, i)
                        for i, o in enumerate(obs)
                        if reads(o, first["target"])
                    ),
                    None,
                )
            if picked is not None:
                disputes.append(
                    {
                        "claim_key": obs[picked[1]]["claim_key"],
                        "source_id": picked[0]["target"]["source_id"],
                        "corrections": [
                            {
                                "correction_id": r["correction_id"],
                                "actor": r["actor"],
                                "at": r["at"],
                                "note": r["note"],
                                "value": r["value"],
                            }
                            for r, _, _ in g
                        ],
                    }
                )
            continue
        head = g[0][0]
        hid = head["correction_id"]
        for r, m, reason in g:
            if not m:
                status[r["correction_id"]] = ("not_applied", not_applied_reason(r))
                continue
            status[r["correction_id"]] = ("applied", reason)
            for i in m:
                o = obs[i]
                if head["verb"] == "not_a_fact":
                    removed.add(i)
                else:
                    fact = dict(o["fact"])
                    fact["value"] = head["value"]
                    new = dict(o)
                    new["fact"] = fact
                    new["stated_value"] = o["fact"]["value"]
                    new["correction_id"] = hid
                    changed[i] = new
                notes[o["claim_key"]] = _NOTE_PREFIX[head["verb"]] + ": " + hid

    out_obs = [changed.get(i, o) for i, o in enumerate(obs) if i not in removed]
    out_obs += added_obs

    statuses = []
    for cid, r in last.items():
        rec = last_corr[cid]
        if rec["target"]["kind"] == "cell":
            continue
        if r["action"] == "withdrawn":
            st = ("withdrawn", None)
        else:
            st = status[cid]
        statuses.append(status_row(rec, st[0], st[1]))

    return Applied(
        runs=runs + added_runs,
        observations=out_obs,
        statuses=statuses,
        notes=notes,
        disputes=disputes,
    )


# ---------------------------------------------------------------- uncovered


def uncovered(ledger_dir, observations, current, *, repo_root="."):
    fl = _load("fact-ledger", repo_root)
    dd = _load("discrepancy-detector", repo_root)
    V = _valuer(fl, dd)
    led = fl.read(ledger_dir)
    active = dd.active_runs(_get(led, "runs"), current)
    cur = [row for row in observations if row["run_id"] in active]
    forced = {r["correction_id"]: r for r in in_force(read(ledger_dir))}

    out = []
    seen = set()
    for c in cur:
        cid = c["correction_id"]
        if cid not in forced:
            continue
        r = forced[cid]
        for o in cur:
            if (
                o["correction_id"] is None
                and o["kind"] == "attribute"
                and o["claim_key"] == c["claim_key"]
                and o["source_id"] == c["source_id"]
                and o["message_id"] == c["message_id"]
                and (c["message_id"] is not None or o["quote"] == c["quote"])
                and V(o["value"]) == V(c["stated_value"])
                and (cid, o["observation_id"]) not in seen
            ):
                seen.add((cid, o["observation_id"]))
                parts = ["factpull correct --id", o["observation_id"]]
                if r["verb"] != "not_a_fact":
                    parts.append(shlex.quote(r["value"]))
                parts.append("--" + r["verb"].replace("_", "-"))
                note = r["note"]
                if any(ch in note for ch in '"\\$`\n\r'):
                    qnote = shlex.quote(note)
                else:
                    qnote = '"' + note + '"'
                parts.append("--note " + qnote)
                command = " ".join(parts)
                message = (
                    f"correction {cid} doesn't cover another reading of the same "
                    f'sentence: {o["entity_type"]} "{o["entity_name"]}" '
                    f'{o["attribute"]} {o["value"]}. Run: {command}'
                )
                out.append(
                    {
                        "correction_id": cid,
                        "observation_id": o["observation_id"],
                        "source_id": o["source_id"],
                        "entity_type": o["entity_type"],
                        "entity_name": o["entity_name"],
                        "attribute": o["attribute"],
                        "value": o["value"],
                        "message": message,
                        "command": command,
                    }
                )
    return out


# ---------------------------------------------------------------- table


def entity_type(*, name="correction", repo_root="."):
    fp = _load("fp-records", repo_root)
    fields = [
        fp.Field(name=n, type=t, nullable=nullable, accepted_values=accepted)
        for n, t, nullable, accepted in _COLUMNS
    ]
    return fp.EntityType(
        name=name,
        description=None,
        primary_key=["correction_id"],
        fields=fields,
        source_ids=[],
    )


def batch(rows, *, name="correction", repo_root="."):
    rl = _load("record-loader", repo_root)
    cols = [c[0] for c in _COLUMNS]
    return rl.RowBatch(
        entity=name,
        columns=cols,
        types=[c[1] for c in _COLUMNS],
        rows=[[None if row[c] is None else str(row[c]) for c in cols] for row in rows],
        provenance=[],
    )
