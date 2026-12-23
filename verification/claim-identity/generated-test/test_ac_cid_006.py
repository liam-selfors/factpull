# hotdocs-criterion: sha256:a4f38ce3cb97c91ae6f837c502e415e889e8895fc77d999284336c704fc28b08
import importlib.util
import sys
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


def _gen_dir():
    return next(p for p in Path(claim_identity.__file__).resolve().parents if p.name == "gen")


def _load_fact_ledger():
    gen = _gen_dir()
    base = gen / "fact-ledger"
    flat = base / "fact_ledger.py"
    path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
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
            "confidence": 1.0,
        },
    }


def _build_ledger(fl):
    runs = []
    for rid, at in (("r1", "2026-01-01T00:00:00Z"), ("r2", "2026-01-02T00:00:00Z")):
        runs.append({
            "run_id": rid,
            "kind": "extract",
            "source_id": "s",
            "content_hash": "0" * 64,
            "model": "m",
            "prompt_version": "v1",
            "pass_no": 1,
            "output_digest": "d-" + rid,
            "started_at": at,
        })
    spec = [
        ("p1", "r1", "ship on Friday", 0, 14),
        ("q1", "r2", "ship on Friday", 0, 14),
        ("q2", "r2", "hire a designer", 20, 35),
        ("q3", "r2", "ship on Friday", 0, 14),
    ]
    observations = []
    for oid, rid, name, start, end in spec:
        fact = _fact(name, start, end)
        observations.append({
            "observation_id": oid,
            "run_id": rid,
            "claim_key": fl.claim_key(fact),
            "fact": fact,
            "message_id": None,
        })
    return fl.Ledger(runs=runs, observations=observations, events=[])


def test_ac_cid_006_cut_registry_is_repaired_to_same_result(tmp_path):
    fl = _load_fact_ledger()
    ledger = _build_ledger(fl)
    repo_root = str(_gen_dir().parent)
    ledger_dir = tmp_path / "ledger"
    ledger_dir.mkdir()
    claims = ledger_dir / "claims.jsonl"

    R = claim_identity.assign(ledger, str(ledger_dir), repo_root=repo_root)
    B = claims.read_bytes()

    ids = field(R, "ids")
    assert ids["q1"] == ids["q3"] == ids["p1"]
    assert ids["q2"] != ids["p1"]
    assert B.count(b"\n") == 4
    assert B.endswith(b"\n")
    assert len(B.splitlines()) == 4

    for n in range(1, len(B)):
        claims.write_bytes(B[:n])
        result = claim_identity.assign(ledger, str(ledger_dir), repo_root=repo_root)
        assert result == R, "cut at byte " + repr(n)
        assert claims.read_bytes() == B, "cut at byte " + repr(n)

    # The cut right after line 3 (q1's and q2's records in place, q3's missing).
    third_end = 0
    for _ in range(3):
        third_end = B.index(b"\n", third_end) + 1
    claims.write_bytes(B[:third_end])
    result = claim_identity.assign(ledger, str(ledger_dir), repo_root=repo_root)
    rids = field(result, "ids")
    assert rids["q3"] == rids["q1"]
    assert rids["q3"] == ids["q3"]
    assert result == R
    assert claims.read_bytes() == B