# hotdocs-criterion: sha256:bb7d26006f7978e9fff6d4df03fc1862c9163dbe338b38fa5d5a53a54f665bea
import importlib.util
import os
import sys
from pathlib import Path

import claim_identity


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(p for p in Path(claim_identity.__file__).resolve().parents if p.name == "gen")


def _fact_ledger():
    base = _gen_dir() / "fact-ledger"
    flat = base / "fact_ledger.py"
    path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fact_ledger")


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


def _run(run_id, started_at):
    return {
        "run_id": run_id,
        "kind": "extract",
        "source_id": "s",
        "content_hash": "0" * 64,
        "model": "m",
        "prompt_version": "v1",
        "pass_no": 1,
        "output_digest": "d-" + run_id,
        "started_at": started_at,
    }


def _build_ledger(fl):
    runs = [
        _run("r1", "2026-01-01T00:00:00Z"),
        _run("r2", "2026-01-01T00:00:01Z"),
    ]
    specs = [
        ("p1", "r1", "ship on Friday", 0, 14),
        ("q1", "r2", "ship on Friday", 0, 14),
        ("q2", "r2", "hire a designer", 20, 35),
        ("q3", "r2", "ship on Friday", 0, 14),
    ]
    observations = []
    for oid, rid, name, start, end in specs:
        fact = _fact(name, start, end)
        observations.append({
            "observation_id": oid,
            "run_id": rid,
            "claim_key": fl.claim_key(fact),
            "fact": fact,
            "message_id": None,
        })
    return fl.Ledger(runs=runs, observations=observations, events=[])


def test_ac_cid_006_cut_registry_reassigns_identically(tmp_path):
    fl = _fact_ledger()
    repo_root = str(_gen_dir().parent)
    ledger = _build_ledger(fl)

    ledger_dir = tmp_path / "ledger"
    ledger_dir.mkdir()
    claims = ledger_dir / claim_identity.FILE

    R = claim_identity.assign(ledger, str(ledger_dir), repo_root=repo_root)
    B = claims.read_bytes()

    ids = field(R, "ids")
    assert ids["q1"] == ids["p1"]
    assert ids["q3"] == ids["p1"]
    assert ids["q2"] != ids["p1"]
    lines = B.split(b"\n")
    assert B.endswith(b"\n")
    assert len(lines) - 1 == 4

    # byte offset of the end of line 3 (after its "\n")
    line_ends = []
    pos = 0
    for line in lines[:-1]:
        pos += len(line) + 1
        line_ends.append(pos)
    cut_after_line_3 = line_ends[2]

    checked_line_3 = False
    for n in range(1, len(B)):
        with open(claims, "wb") as f:
            f.write(B[:n])
        result = claim_identity.assign(ledger, str(ledger_dir), repo_root=repo_root)
        assert result == R, "cut at byte " + repr(n)
        assert claims.read_bytes() == B, "cut at byte " + repr(n)
        if n == cut_after_line_3:
            rids = field(result, "ids")
            assert rids["q3"] == rids["q1"]
            assert rids["q3"] == ids["q1"]
            checked_line_3 = True

    assert checked_line_3