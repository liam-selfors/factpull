"""Correction ledger: a person's corrections of what sources state."""

import dataclasses
import hashlib
import importlib.util
import json
import os
import sys
from pathlib import Path

FILE = "corrections.jsonl"
VERBS = ("source_wrong", "misread", "not_a_fact", "missing")
STATUSES = ("applied", "not_applied", "disputed", "withdrawn")
_FIELDS = ("correction_id", "at", "action", "actor", "note", "verb", "target", "value")
_NOTES = {"source_wrong": "source corrected: ", "misread": "misread: ", "not_a_fact": "not a fact: "}


class CorrectionError(Exception):
    pass


@dataclasses.dataclass
class Applied:
    runs: list
    observations: list
    statuses: list
    notes: dict
    disputes: list


def _get(obj, name):
    if isinstance(obj, dict):
        return obj[name]
    return getattr(obj, name)


def _tool_root():
    here = Path(__file__).resolve().parent
    for p in [here, *here.parents]:
        if p.name == "gen":
            return p.parent
    return None


def _load(slug, repo_root):
    name = slug.replace("-", "_")
    directory = Path(repo_root) / "gen" / slug
    if not directory.is_dir():
        directory = _tool_root() / "gen" / slug
    path = (directory / (name + ".py")).resolve()
    existing = sys.modules.get(name)
    existing_file = getattr(existing, "__file__", None)
    if existing_file is not None and Path(existing_file).resolve() == path:
        return existing
    spec = importlib.util.spec_from_file_location(name, str(path))
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def read(ledger_dir):
    path = os.path.join(ledger_dir, FILE)
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        text = f.read()
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    records = []
    for n, line in enumerate(lines, 1):
        try:
            record = json.loads(line)
        except ValueError as e:
            raise CorrectionError(f"{path}: line {n}: not JSON: {e}") from e
        if not isinstance(record, dict) or any(k not in record for k in _FIELDS):
            raise CorrectionError(f"{path}: line {n}: not a correction record")
        records.append(record)
    return records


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
    runs = list(_get(ledger, "runs"))
    observations = list(_get(ledger, "observations"))
    run_by_id = {r["run_id"]: r for r in runs}

    def src(o):
        return run_by_id[o["run_id"]]["source_id"]

    def val(v):
        return dd.canonical(fl.normalize(str(v)))

    active = [
        i for i, o in enumerate(observations)
        if current.get(run_by_id[o["run_id"]]["source_id"]) == run_by_id[o["run_id"]]["content_hash"]
    ]

    order = []
    last = {}
    last_corrected = {}
    for r in records:
        cid = r["correction_id"]
        if cid not in last:
            order.append(cid)
        last[cid] = r
        if r["action"] == "corrected":
            last_corrected[cid] = r

    forced = in_force(records)
    status = {}
    for cid in order:
        if last[cid]["action"] == "withdrawn" and last[cid]["target"]["kind"] != "cell":
            status[cid] = ("withdrawn", None)

    groups = {}
    for r in forced:
        if r["target"]["kind"] == "statement":
            groups.setdefault(json.dumps(r["target"], sort_keys=True), []).append(r)

    changes = {}
    removed = set()
    notes = {}
    disputes = []
    added_runs = []
    added_obs = []

    for group in groups.values():
        target = group[0]["target"]
        if len({(r["verb"], r["value"]) for r in group}) > 1:
            same = [
                i for i, o in enumerate(observations)
                if src(o) == target["source_id"] and o.get("claim_id") == target["claim_id"]
            ]
            same_active = [i for i in same if i in active]
            chosen = same_active[0] if same_active else same[0]
            disputes.append({
                "claim_key": observations[chosen]["claim_key"],
                "source_id": target["source_id"],
                "corrections": [
                    {"correction_id": r["correction_id"], "actor": r["actor"], "at": r["at"],
                     "note": r["note"], "value": r["value"]}
                    for r in group
                ],
            })
            for r in group:
                status[r["correction_id"]] = ("disputed", None)
            continue
        for r in group:
            cid = r["correction_id"]
            same = [
                i for i in active
                if src(observations[i]) == target["source_id"]
                and observations[i].get("claim_id") == target["claim_id"]
                and observations[i].get("message_id") == target["message_id"]
            ]
            matches = [i for i in same if val(observations[i]["fact"]["value"]) == target["stated_value"]]
            if matches:
                status[cid] = ("applied", None)
                for i in matches:
                    if r["verb"] == "not_a_fact":
                        removed.add(i)
                    else:
                        changes[i] = r
                    notes[observations[i]["claim_key"]] = _NOTES[r["verb"]] + cid
            elif any(val(observations[i]["fact"]["value"]) == r["value"] for i in same):
                status[cid] = ("not_applied", "source_now_agrees")
            elif same:
                status[cid] = ("not_applied", "source_now_states " + val(observations[same[0]]["fact"]["value"]))
            else:
                status[cid] = ("not_applied", "statement_gone")

    for r in forced:
        target = r["target"]
        if target["kind"] != "missing":
            continue
        cid = r["correction_id"]
        if target["source_id"] in current:
            rid = "correction:" + cid
            added_runs.append({
                "run_id": rid, "kind": "correction", "source_id": target["source_id"],
                "content_hash": current[target["source_id"]], "model": None, "prompt_version": None,
                "pass_no": 1, "output_digest": None, "started_at": r["at"],
            })
            fact = {
                "kind": "attribute", "entity_type": target["entity_type"],
                "entity_name": target["entity_name"], "attribute": target["attribute"],
                "value": r["value"], "value_type": None, "target_type": None, "target_name": None,
                "relation": None,
                "evidence": {"source_id": target["source_id"], "location": None,
                             "quote": target["quote"], "confidence": 1.0},
            }
            added_obs.append({
                "observation_id": rid, "run_id": rid, "claim_key": fl.claim_key(fact), "fact": fact,
                "message_id": target["message_id"], "correction_id": cid, "entered_by": r["actor"],
            })
            status[cid] = ("applied", None)
        else:
            status[cid] = ("not_applied", "statement_gone")

    out = []
    for i, o in enumerate(observations):
        if i in removed:
            continue
        if i in changes:
            r = changes[i]
            new = dict(o)
            new["fact"] = dict(o["fact"])
            new["fact"]["value"] = r["value"]
            new["stated_value"] = o["fact"]["value"]
            new["correction_id"] = r["correction_id"]
            out.append(new)
        else:
            out.append(o)
    out.extend(added_obs)

    statuses = [
        status_row(last_corrected.get(cid, last[cid]), *status[cid]) for cid in order if cid in status
    ]
    return Applied(runs=runs + added_runs, observations=out, statuses=statuses, notes=notes, disputes=disputes)


_COLUMNS = (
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
        fp.Field(name=n, type=t, nullable=nullable, description=None,
                 accepted_values=None if accepted is None else list(accepted))
        for n, t, nullable, accepted in _COLUMNS
    ]
    return fp.EntityType(name=name, description=None, primary_key=["correction_id"],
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
