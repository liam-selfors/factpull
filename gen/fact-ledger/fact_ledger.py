"""Fact ledger: append-only record of runs, observations and audit events."""

import hashlib
import json
import os
from dataclasses import dataclass, field

FILES = ("runs.jsonl", "observations.jsonl", "audit.jsonl")


class LedgerError(Exception):
    pass


@dataclass(eq=True)
class Ledger:
    runs: list = field(default_factory=list)
    observations: list = field(default_factory=list)
    events: list = field(default_factory=list)


def normalize(text):
    if text is None:
        return ""
    return " ".join(text.casefold().split())


def claim_key(fact):
    kind = fact["kind"]
    if kind == "entity":
        parts = ["entity", fact["entity_type"], normalize(fact["entity_name"])]
    elif kind == "attribute":
        parts = [
            "attribute",
            fact["entity_type"],
            normalize(fact["entity_name"]),
            normalize(fact["attribute"]),
        ]
    else:
        parts = [
            "relationship",
            fact["entity_type"],
            normalize(fact["entity_name"]),
            normalize(fact["relation"]),
            fact["target_type"],
            normalize(fact["target_name"]),
        ]
    return "|".join(parts)


def _hash16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    return _hash16(
        "|".join(
            [source_id, content_hash, model, prompt_version, str(pass_no), output_digest]
        )
    )


def observation_id(run_id, fact):
    return _hash16(
        run_id
        + "|"
        + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    )


def _read_file(ledger_dir, name):
    path = os.path.join(ledger_dir, name)
    if not os.path.exists(path):
        return []
    with open(path, "r", encoding="utf-8", newline="") as f:
        content = f.read()
    records = []
    for lineno, line in enumerate(content.split("\n"), start=1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except ValueError:
            record = None
        if not isinstance(record, dict):
            raise LedgerError(f"{name}: line {lineno}: not a JSON object")
        records.append(record)
    return records


def read(ledger_dir):
    return Ledger(
        runs=_read_file(ledger_dir, FILES[0]),
        observations=_read_file(ledger_dir, FILES[1]),
        events=_read_file(ledger_dir, FILES[2]),
    )


def _write(path, records):
    with open(path, "a", encoding="utf-8", newline="") as f:
        for record in records:
            f.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


def append(ledger_dir, runs, observations, events):
    os.makedirs(ledger_dir, exist_ok=True)
    for name in FILES:
        open(os.path.join(ledger_dir, name), "a", encoding="utf-8").close()
    existing = read(ledger_dir)

    seen_runs = {r["run_id"] for r in existing.runs}
    new_runs = []
    for r in runs:
        if r["run_id"] not in seen_runs:
            seen_runs.add(r["run_id"])
            new_runs.append(r)

    seen_obs = {o["observation_id"] for o in existing.observations}
    new_obs = []
    for o in observations:
        if o["observation_id"] not in seen_obs:
            seen_obs.add(o["observation_id"])
            new_obs.append(o)

    _write(os.path.join(ledger_dir, FILES[0]), new_runs)
    _write(os.path.join(ledger_dir, FILES[1]), new_obs)
    _write(os.path.join(ledger_dir, FILES[2]), events)
