"""Correction ledger: a person's corrections of what sources state."""

import dataclasses
import hashlib
import importlib.util
import json
import os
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


class CorrectionError(Exception):
    pass


@dataclasses.dataclass(eq=True)
class Applied:
    runs: list
    observations: list
    statuses: list
    notes: dict
    disputes: list


# ---------------------------------------------------------------- loading


def _tool_root():
    p = os.path.dirname(os.path.abspath(__file__))
    while os.path.basename(p) != "gen" and os.path.dirname(p) != p:
        p = os.path.dirname(p)
    return os.path.dirname(p)


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    d = os.path.join(repo_root, "gen", slug)
    if not os.path.isdir(d):
        d = os.path.join(_tool_root(), "gen", slug)
    path = os.path.join(d, name + ".py")
    mod = sys.modules.get(name)
    if mod is not None and getattr(mod, "__file__", None) and os.path.realpath(mod.__file__) == os.path.realpath(path):
        return mod
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _get(obj, key):
    if isinstance(obj, dict):
        return obj.get(key)
    return getattr(obj, key, None)


# ---------------------------------------------------------------- records


def read(ledger_dir):
    path = os.path.join(ledger_dir, FILE)
    if not os.path.exists(path):
        return []
    out = []
    with open(path, encoding="utf-8") as fh:
        for n, line in enumerate(fh.read().splitlines(), 1):
            try:
                rec = json.loads(line)
            except ValueError:
                rec = None
            if not isinstance(rec, dict) or not all(k in rec for k in _FIELDS):
                raise CorrectionError(f"{path}: line {n} is not a correction record")
            out.append(rec)
    return out


def append(ledger_dir, records):
    os.makedirs(ledger_dir, exist_ok=True)
    data = "".join(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n" for r in records)
    with open(os.path.join(ledger_dir, FILE), "a", encoding="utf-8") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())


def correction_id(target, verb, value, actor):
    text = "correction|" + json.dumps([target, verb, value, actor], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _last_records(records):
    last = {}
    for r in records:
        last.pop(r["correction_id"], None) if False else None
        if r["correction_id"] not in last:
            last[r["correction_id"]] = r
        last[r["correction_id"]] = r
    return last


def in_force(records):
    last = {}
    for r in records:
        last.setdefault(r["correction_id"], r)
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


def apply(ledger, current, records, *, repo_root="."):
    fl = _load("fact-ledger", repo_root)
    dd = _load("discrepancy-detector", repo_root)

    def w(v):
        if v is None:
            return None
        if isinstance(v, bool):
            return "true" if v else "false"
        return dd.canonical(fl.normalize(str(v)))

    runs = list(_get(ledger, "runs"))
    observations = list(_get(ledger, "observations"))
    runs_by_id = {_get(r, "run_id"): r for r in runs}

    def source_of(o):
        return _get(runs_by_id[_get(o, "run_id")], "source_id")

    def is_active(o):
        run = runs_by_id[_get(o, "run_id")]
        return _get(run, "content_hash") == current.get(_get(run, "source_id"))

    active = [o for o in observations if is_active(o)]

    def same_statement(o, target):
        return (source_of(o) == target["source_id"]
                and _get(o, "claim_id") == target["claim_id"]
                and _get(o, "message_id") == target["message_id"])

    def obs_value(o):
        return w(_get(_get(o, "fact"), "value"))

    def target_key(target):
        t = dict(target)
        t["stated_value"] = w(t["stated_value"])
        return json.dumps(t, sort_keys=True, ensure_ascii=False)

    forced = in_force(records)
    result = {}
    replaced = {}
    removed = set()
    notes = {}
    disputes = []
    added_runs = []
    added_obs = []

    groups = {}
    for r in forced:
        if r["target"]["kind"] == "statement":
            groups.setdefault(target_key(r["target"]), []).append(r)

    for grp in groups.values():
        target = grp[0]["target"]
        if len({(r["verb"], w(r["value"])) for r in grp}) > 1:
            cands = ([o for o in active if source_of(o) == target["source_id"] and _get(o, "claim_id") == target["claim_id"]]
                     + [o for o in observations if source_of(o) == target["source_id"] and _get(o, "claim_id") == target["claim_id"]])
            disputes.append({
                "claim_key": _get(cands[0], "claim_key"),
                "source_id": target["source_id"],
                "corrections": [
                    {"correction_id": r["correction_id"], "actor": r["actor"], "at": r["at"],
                     "note": r["note"], "value": r["value"]}
                    for r in grp
                ],
            })
            for r in grp:
                result[r["correction_id"]] = ("disputed", None)
            continue
        for r in grp:
            cid = r["correction_id"]
            stated = w(target["stated_value"])
            idxs = [i for i, o in enumerate(observations)
                    if is_active(o) and same_statement(o, target) and obs_value(o) == stated]
            if idxs:
                result[cid] = ("applied", None)
                for i in idxs:
                    o = observations[i]
                    notes[_get(o, "claim_key")] = f"{_NOTE_PREFIX[r['verb']]}: {cid}"
                    if r["verb"] == "not_a_fact":
                        removed.add(i)
                    else:
                        fact = dict(_get(o, "fact"))
                        before = fact["value"]
                        fact["value"] = r["value"]
                        new = dict(o)
                        new["fact"] = fact
                        new["stated_value"] = before
                        new["correction_id"] = cid
                        replaced[i] = new
                continue
            others = [o for o in active if same_statement(o, target)]
            wanted = w(r["value"])
            if any(obs_value(o) == wanted for o in others):
                reason = "source_now_agrees"
            elif others:
                reason = f"source_now_states {obs_value(others[0])}"
            else:
                reason = "statement_gone"
            result[cid] = ("not_applied", reason)

    for r in forced:
        target = r["target"]
        if target["kind"] != "missing":
            continue
        cid = r["correction_id"]
        source = target["source_id"]
        if source not in current:
            result[cid] = ("not_applied", "statement_gone")
            continue
        run_id = f"correction:{cid}"
        fact = {
            "kind": "attribute",
            "entity_type": target["entity_type"],
            "entity_name": target["entity_name"],
            "attribute": target["attribute"],
            "value": r["value"],
            "value_type": None,
            "target_type": None,
            "target_name": None,
            "relation": None,
            "evidence": {"source_id": source, "location": None, "quote": target["quote"], "confidence": 1.0},
        }
        added_runs.append({
            "run_id": run_id, "kind": "correction", "source_id": source,
            "content_hash": current[source], "model": None, "prompt_version": None,
            "pass_no": 1, "output_digest": None, "started_at": r["at"],
        })
        added_obs.append({
            "observation_id": run_id, "run_id": run_id, "claim_key": fl.claim_key(fact),
            "fact": fact, "message_id": target["message_id"], "correction_id": cid,
            "entered_by": r["actor"],
        })
        result[cid] = ("applied", None)

    last = {}
    last_corrected = {}
    for r in records:
        last.setdefault(r["correction_id"], r)
        last[r["correction_id"]] = r
        if r["action"] == "corrected":
            last_corrected[r["correction_id"]] = r

    statuses = []
    for cid, rec in last.items():
        if rec["target"]["kind"] == "cell":
            continue
        base = last_corrected.get(cid, rec)
        if rec["action"] == "withdrawn":
            statuses.append(status_row(base, "withdrawn", None))
        else:
            status, reason = result[cid]
            statuses.append(status_row(base, status, reason))

    out_obs = [replaced.get(i, o) for i, o in enumerate(observations) if i not in removed] + added_obs
    return Applied(runs=runs + added_runs, observations=out_obs, statuses=statuses, notes=notes, disputes=disputes)


# ---------------------------------------------------------------- table


_TABLE = (
    ("correction_id", "string", False, None),
    ("verb", "string", False, VERBS),
    ("actor", "string", False, None),
    ("corrected_at", "timestamp_tz", False, None),
    ("note", "string", True, None),
    ("target", "string", False, None),
    ("source_id", "string", False, None),
    ("stated_value", "string", True, None),
    ("value", "string", True, None),
    ("status", "string", False, STATUSES),
    ("reason", "string", True, None),
)


def entity_type(*, name="correction", repo_root="."):
    fp = _load("fp-records", repo_root)
    fields = [
        fp.Field(name=n, type=t, nullable=nl, accepted_values=None if av is None else list(av))
        for n, t, nl, av in _TABLE
    ]
    return fp.EntityType(name=name, description=None, primary_key=["correction_id"],
                         fields=fields, source_ids=[])


def batch(rows, *, name="correction", repo_root="."):
    rl = _load("record-loader", repo_root)
    columns = [n for n, _, _, _ in _TABLE]
    types = [t for _, t, _, _ in _TABLE]
    cells = [[None if row[c] is None else str(row[c]) for c in columns] for row in rows]
    return rl.RowBatch(entity=name, columns=columns, types=types, rows=cells, provenance=[])
