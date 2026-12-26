# hotdocs-criterion: sha256:018b6187a718ad5d82c968295a4dd43dc0d89d118d9a6a499e1ebab23abc84d7
"""AC-CID-004 (covers R-CID-002): assign is deterministic, idempotent and
keeps previously registered IDs when a later run's claim joins one."""

import importlib.util
import os
import sys
import time
from pathlib import Path

import claim_identity


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


FAKE_FACT_LEDGER = '''
import dataclasses
import hashlib
import json
import os

FILES = ("runs.jsonl", "observations.jsonl", "audit.jsonl")


class LedgerError(Exception):
    pass


@dataclasses.dataclass(eq=True)
class Ledger:
    runs: list
    observations: list
    events: list


def normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def claim_key(fact):
    kind = fact["kind"]
    if kind == "entity":
        parts = ["entity", fact["entity_type"], normalize(fact["entity_name"])]
    elif kind == "attribute":
        parts = ["attribute", fact["entity_type"], normalize(fact["entity_name"]),
                 normalize(fact["attribute"])]
    else:
        parts = ["relationship", fact["entity_type"], normalize(fact["entity_name"]),
                 normalize(fact["relation"]), fact["target_type"],
                 normalize(fact["target_name"])]
    return "|".join(parts)


def run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    text = "|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest])
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def observation_id(run_id, fact):
    text = run_id + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _read_file(path):
    out = []
    if not os.path.exists(path):
        return out
    with open(path, encoding="utf-8") as fh:
        for n, line in enumerate(fh, 1):
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except ValueError:
                raise LedgerError(path + " line " + str(n))
            if not isinstance(rec, dict):
                raise LedgerError(path + " line " + str(n))
            out.append(rec)
    return out


def read(ledger_dir):
    lists = [_read_file(os.path.join(ledger_dir, name)) for name in FILES]
    return Ledger(runs=lists[0], observations=lists[1], events=lists[2])


def append(ledger_dir, runs, observations, events):
    os.makedirs(ledger_dir, exist_ok=True)
    current = read(ledger_dir)
    have_runs = set(r["run_id"] for r in current.runs)
    have_obs = set(o["observation_id"] for o in current.observations)
    groups = [
        (FILES[0], [r for r in runs if r["run_id"] not in have_runs]),
        (FILES[1], [o for o in observations if o["observation_id"] not in have_obs]),
        (FILES[2], list(events)),
    ]
    for name, recs in groups:
        with open(os.path.join(ledger_dir, name), "a", encoding="utf-8") as fh:
            for rec in recs:
                fh.write(json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\\n")
'''


def _fact(name, start, end):
    return {
        "kind": "entity",
        "entity_type": "decision",
        "entity_name": name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": "s",
            "location": {"start": start, "end": end},
            "quote": name,
            "confidence": 0.9,
        },
    }


def _run(fl, n):
    rid = fl.run_id("s", "hash" + str(n), "model-x", "v1", n, "digest" + str(n))
    return {
        "run_id": rid,
        "kind": "extract",
        "source_id": "s",
        "content_hash": "hash" + str(n),
        "model": "model-x",
        "prompt_version": "v1",
        "pass_no": n,
        "output_digest": "digest" + str(n),
        "started_at": "2026-01-0" + str(n) + "T00:00:00Z",
    }


def _obs(fl, run, fact):
    return {
        "observation_id": fl.observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": fl.claim_key(fact),
        "fact": fact,
        "message_id": None,
    }


def test_assign_deterministic_idempotent_and_stable(tmp_path):
    repo_root = tmp_path / "repo"
    dep_dir = repo_root / "gen" / "fact-ledger"
    dep_dir.mkdir(parents=True)
    dep_path = dep_dir / "fact_ledger.py"
    dep_path.write_text(FAKE_FACT_LEDGER, encoding="utf-8")

    saved = sys.modules.get("fact_ledger")
    try:
        fl = load_module(str(dep_path), "fact_ledger")

        r1, r2, r3, r4 = _run(fl, 1), _run(fl, 2), _run(fl, 3), _run(fl, 4)
        o1 = _obs(fl, r1, _fact("jog dial for volume", 0, 20))
        o2 = _obs(fl, r1, _fact("touchscreen for navigation", 40, 70))
        o3 = _obs(fl, r2, _fact("jog dial for volume", 0, 20))
        o4 = _obs(fl, r2, _fact("physical buttons for climate", 100, 130))
        o5 = _obs(fl, r3, _fact("touchscreen for navigation", 40, 70))
        o6 = _obs(fl, r3, _fact("voice control", 200, 215))
        o7 = _obs(fl, r4, _fact("jog-dial for volume level", 0, 30))
        first_six = [o1, o2, o3, o4, o5, o6]

        ledger = fl.Ledger(runs=[r1, r2, r3], observations=list(first_six), events=[])

        d1 = tmp_path / "d1"
        d2 = tmp_path / "d2"
        d1.mkdir()
        d2.mkdir()

        res1 = claim_identity.assign(ledger, str(d1), repo_root=str(repo_root))
        res2 = claim_identity.assign(ledger, str(d2), repo_root=str(repo_root))

        f1 = d1 / claim_identity.FILE
        f2 = d2 / claim_identity.FILE
        assert res1 == res2
        bytes1 = f1.read_bytes()
        assert bytes1 == f2.read_bytes()

        ids1 = field(res1, "ids")
        for o in first_six:
            assert o["observation_id"] in ids1
        lines1 = bytes1.splitlines(keepends=True)
        assert len(lines1) == 6

        mtime_before = os.stat(f1).st_mtime_ns
        time.sleep(0.05)
        res_again = claim_identity.assign(ledger, str(d1), repo_root=str(repo_root))
        assert res_again == res1
        assert f1.read_bytes() == bytes1
        assert os.stat(f1).st_mtime_ns == mtime_before

        bigger = fl.Ledger(runs=[r1, r2, r3, r4], observations=first_six + [o7], events=[])
        res3 = claim_identity.assign(bigger, str(d1), repo_root=str(repo_root))

        lines3 = f1.read_bytes().splitlines(keepends=True)
        assert len(lines3) >= 7
        assert lines3[:6] == lines1

        ids3 = field(res3, "ids")
        for o in first_six:
            oid = o["observation_id"]
            assert ids3[oid] == ids1[oid]
        assert ids3[o7["observation_id"]] == ids3[o1["observation_id"]]
    finally:
        if saved is None:
            sys.modules.pop("fact_ledger", None)
        else:
            sys.modules["fact_ledger"] = saved