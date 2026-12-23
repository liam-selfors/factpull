"""Fact ledger: append-only JSON Lines record of runs, observations and audit events."""

import hashlib
import json
import os
import re
from dataclasses import dataclass

FILES = ("runs.jsonl", "observations.jsonl", "audit.jsonl")

_WS = re.compile(r"\s+")


class LedgerError(Exception):
    pass


@dataclass(eq=True)
class Ledger:
    runs: list
    observations: list
    events: list


def normalize(text):
    if text is None:
        return ""
    return _WS.sub(" ", text.casefold()).strip()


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


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    return _sha16(
        "|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest])
    )


def observation_id(run_id, fact):
    return _sha16(
        run_id
        + "|"
        + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    )


def _parse(path):
    """Return a list of (raw_line_bytes, record_or_None) for the file at path."""
    with open(path, "rb") as fh:
        data = fh.read()
    lines = data.split(b"\n")
    out = []
    last = len(lines) - 1
    for i, raw in enumerate(lines):
        full = raw if i == last else raw + b"\n"
        if i == last and raw == b"":
            break
        text = raw.decode("utf-8")
        if not text.strip():
            out.append((full, None))
            continue
        try:
            record = json.loads(text)
        except ValueError:
            record = None
        if not isinstance(record, dict):
            raise LedgerError(f"{path}: line {i + 1} is not a JSON object")
        out.append((full, record))
    return out


def _records(path):
    if not os.path.exists(path):
        return []
    return [rec for _, rec in _parse(path) if rec is not None]


def read(ledger_dir):
    runs, observations, events = (_records(os.path.join(ledger_dir, name)) for name in FILES)
    return Ledger(runs=runs, observations=observations, events=events)


def _line(record):
    return json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n"


def append(ledger_dir, runs, observations, events):
    os.makedirs(ledger_dir, exist_ok=True)
    runs_path, obs_path, audit_path = (os.path.join(ledger_dir, name) for name in FILES)
    for path in (runs_path, obs_path, audit_path):
        open(path, "a", encoding="utf-8").close()

    for path, records, key in (
        (runs_path, runs, "run_id"),
        (obs_path, observations, "observation_id"),
    ):
        seen = {rec.get(key) for rec in _records(path)}
        with open(path, "a", encoding="utf-8", newline="") as fh:
            for rec in records:
                if rec[key] in seen:
                    continue
                seen.add(rec[key])
                fh.write(_line(rec))

    with open(audit_path, "a", encoding="utf-8", newline="") as fh:
        for rec in events:
            fh.write(_line(rec))


def remove(ledger_dir, observation_ids, event_ids):
    plans = []
    counts = []
    for name, key, ids in (
        ("observations.jsonl", "observation_id", observation_ids),
        ("audit.jsonl", "event_id", event_ids),
    ):
        path = os.path.join(ledger_dir, name)
        if not os.path.exists(path):
            counts.append(0)
            continue
        kept = []
        removed = 0
        for raw, rec in _parse(path):
            if rec is not None and rec.get(key) in ids:
                removed += 1
            else:
                kept.append(raw)
        counts.append(removed)
        if removed:
            plans.append((path, kept))

    for path, kept in plans:
        tmp = path + ".tmp"
        with open(tmp, "wb") as fh:
            fh.write(b"".join(kept))
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)

    return counts[0], counts[1]
