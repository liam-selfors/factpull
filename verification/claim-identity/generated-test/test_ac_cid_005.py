# hotdocs-criterion: sha256:b0bfecb24e7bfa840286da58b27ac5c48f73d02d0657d4b0af08884153a9d661
import importlib.util
import os
import sys
from pathlib import Path

import pytest

import claim_identity


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


FAKE_FACT_LEDGER = r'''
import hashlib
import json
import os
import re
from dataclasses import dataclass

FILES = ("runs.jsonl", "observations.jsonl", "audit.jsonl")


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
    return re.sub(r"\s+", " ", str(text).casefold()).strip()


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
    return "|".join(str(p) for p in parts)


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
    return Ledger(
        _read_file(os.path.join(ledger_dir, FILES[0])),
        _read_file(os.path.join(ledger_dir, FILES[1])),
        _read_file(os.path.join(ledger_dir, FILES[2])),
    )


def append(ledger_dir, runs, observations, events):
    os.makedirs(ledger_dir, exist_ok=True)
    have = read(ledger_dir)
    run_ids = {r["run_id"] for r in have.runs}
    obs_ids = {o["observation_id"] for o in have.observations}
    groups = (
        (FILES[0], [r for r in runs if r["run_id"] not in run_ids]),
        (FILES[1], [o for o in observations if o["observation_id"] not in obs_ids]),
        (FILES[2], list(events)),
    )
    for name, recs in groups:
        with open(os.path.join(ledger_dir, name), "a", encoding="utf-8") as fh:
            for rec in recs:
                fh.write(json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n")
'''


def _fact(kind, entity_type, entity_name, attribute=None, value=None,
          relation=None, target_type=None, target_name=None,
          source_id="docs/report.txt", start=0, end=10):
    return {
        "kind": kind,
        "entity_type": entity_type,
        "entity_name": entity_name,
        "attribute": attribute,
        "value": value,
        "value_type": None if value is None else "string",
        "target_type": target_type,
        "target_name": target_name,
        "relation": relation,
        "evidence": {
            "source_id": source_id,
            "location": {"start": start, "end": end},
            "quote": entity_name,
            "confidence": 0.9,
        },
    }


def _build_ledger(fl):
    source_id = "docs/report.txt"
    content_hash = "ab" * 32
    run_a = fl.run_id(source_id, content_hash, "model-x", "v1", 1, "digest-a")
    run_b = fl.run_id(source_id, content_hash, "model-x", "v1", 2, "digest-b")
    runs = []
    for rid, pass_no, digest in ((run_a, 1, "digest-a"), (run_b, 2, "digest-b")):
        runs.append({
            "run_id": rid,
            "kind": "extract",
            "source_id": source_id,
            "content_hash": content_hash,
            "model": "model-x",
            "prompt_version": "v1",
            "pass_no": pass_no,
            "output_digest": digest,
            "started_at": "2026-01-01T00:00:00Z",
        })
    facts_a = [
        _fact("entity", "company", "Acme Corp", start=0, end=9),
        _fact("attribute", "company", "Acme Corp", attribute="founded", value="1999",
              start=10, end=30),
        _fact("relationship", "company", "Acme Corp", relation="owns",
              target_type="company", target_name="Widget Ltd", start=31, end=60),
    ]
    facts_b = [
        _fact("entity", "company", "Acme Corp", start=0, end=9),
        _fact("attribute", "company", "Acme Corporation", attribute="founded",
              value="1999", start=12, end=28),
        _fact("entity", "person", "Jane Doe", start=70, end=78),
    ]
    observations = []
    for rid, facts in ((run_a, facts_a), (run_b, facts_b)):
        for i, fact in enumerate(facts):
            observations.append({
                "observation_id": fl.observation_id(rid, fact),
                "run_id": rid,
                "claim_key": fl.claim_key(fact),
                "fact": fact,
                "message_id": "msg-" + rid + "-" + str(i),
            })
    return fl.Ledger(runs, observations, [])


def test_ac_cid_005(tmp_path):
    repo_root = tmp_path / "repo"
    fake_dir = repo_root / "gen" / "fact-ledger"
    fake_dir.mkdir(parents=True)
    fake_path = fake_dir / "fact_ledger.py"
    fake_path.write_text(FAKE_FACT_LEDGER, encoding="utf-8")

    had_old = "fact_ledger" in sys.modules
    old = sys.modules.get("fact_ledger")
    try:
        fl = load_module(str(fake_path), "fact_ledger")
        ledger = _build_ledger(fl)
        o1_id = ledger.observations[0]["observation_id"]

        ledger_dir = str(tmp_path / "ledger")
        os.makedirs(ledger_dir)
        path = os.path.join(ledger_dir, claim_identity.FILE)
        root = str(repo_root)

        first = claim_identity.assign(ledger, ledger_dir, repo_root=root)
        with open(path, "rb") as fh:
            B = fh.read()
        raw_lines = B.splitlines(keepends=True)
        assert len(raw_lines) == 6
        assert all(line.endswith(b"\n") for line in raw_lines)
        assert len(field(first, "ids")) == 6

        # 1. A build killed while writing: the file is cut short.
        with open(path, "wb") as fh:
            fh.write(B[:-15])
        second = claim_identity.assign(ledger, ledger_dir, repo_root=root)
        assert second == first
        with open(path, "rb") as fh:
            assert fh.read() == B

        # 2. A bad line that is not the last one.
        bad = raw_lines[0] + b"{not json\n" + b"".join(raw_lines[2:])
        with open(path, "wb") as fh:
            fh.write(bad)
        with pytest.raises(claim_identity.RegistryError) as info:
            claim_identity.assign(ledger, ledger_dir, repo_root=root)
        expected = ("cannot read " + path + " line 2: not a claim record; restore it "
                    "from a backup or remove the file to number the claims afresh")
        assert str(info.value) == expected
        with open(path, "rb") as fh:
            assert fh.read() == bad

        # 3. The first record repeated at the end.
        dup = B + raw_lines[0]
        with open(path, "wb") as fh:
            fh.write(dup)
        with pytest.raises(claim_identity.RegistryError) as info:
            claim_identity.assign(ledger, ledger_dir, repo_root=root)
        assert str(info.value).endswith(
            "line 7: observation " + o1_id + " is registered twice")
        with open(path, "rb") as fh:
            assert fh.read() == dup
    finally:
        if had_old:
            sys.modules["fact_ledger"] = old
        else:
            sys.modules.pop("fact_ledger", None)