# hotdocs-criterion: sha256:29e5ad1687b04d7090f0261260e48c50bee2354f68dfdec4e6a1a2d4f9ca73a3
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


def _fact_ledger():
    gen = next(p for p in Path(claim_identity.__file__).resolve().parents if p.name == "gen")
    base = gen / "fact-ledger"
    flat = base / "fact_ledger.py"
    path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fact_ledger")


SOURCE = "doc.txt"


def _fact(name, start, end):
    return {
        "kind": "entity",
        "entity_type": "company",
        "entity_name": name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": SOURCE,
            "location": {"start": start, "end": end},
            "quote": name,
            "confidence": 0.9,
        },
    }


def _build_ledger(fl):
    runs = []
    observations = []
    plan = [
        ("d1", [("Acme", 0, 4), ("Globex", 10, 16)]),     # o1, o2
        ("d2", [("Acme", 20, 24), ("Globex", 30, 36)]),   # o3, o4
        ("d3", [("Initech", 40, 47), ("Acme", 50, 54)]),  # o5, o6
    ]
    for pass_no, (digest, facts) in enumerate(plan, start=1):
        rid = fl.run_id(SOURCE, "a" * 64, "model-x", "v1", pass_no, digest)
        runs.append({
            "run_id": rid,
            "kind": "extract",
            "source_id": SOURCE,
            "content_hash": "a" * 64,
            "model": "model-x",
            "prompt_version": "v1",
            "pass_no": pass_no,
            "output_digest": digest,
            "started_at": "2026-01-0" + str(pass_no) + "T00:00:00Z",
        })
        for name, start, end in facts:
            fact = _fact(name, start, end)
            observations.append({
                "observation_id": fl.observation_id(rid, fact),
                "run_id": rid,
                "claim_key": fl.claim_key(fact),
                "fact": fact,
                "message_id": None,
            })
    return runs, observations


def _setup(tmp_path):
    fl = _fact_ledger()
    runs, observations = _build_ledger(fl)
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    ledger_dir = tmp_path / "ledger"
    ledger_dir.mkdir()
    ledger = fl.Ledger(runs=runs, observations=observations, events=[])
    result = claim_identity.assign(ledger, str(ledger_dir), repo_root=str(repo_root))
    path = ledger_dir / claim_identity.FILE
    data = path.read_bytes()
    ids = [o["observation_id"] for o in observations]
    return fl, runs, observations, ids, repo_root, ledger_dir, result, path, data


def _tmp_files(ledger_dir):
    return [n for n in os.listdir(ledger_dir) if n.endswith(".tmp")]


def test_remove_drops_first_line_and_others_keep_their_ids(tmp_path):
    fl, runs, observations, ids, repo_root, ledger_dir, result, path, data = _setup(tmp_path)
    o1, o2, o3, o4, o5, o6 = ids
    r_ids = field(result, "ids")
    # sanity on the fixture: o3 and o6 joined o1's ID
    assert r_ids[o3] == r_ids[o1]
    assert r_ids[o6] == r_ids[o1]
    lines = data.splitlines(keepends=True)
    assert len(lines) == 6

    removed = claim_identity.remove(str(ledger_dir), {o1})
    assert removed == 1
    assert path.read_bytes() == b"".join(lines[1:])
    assert _tmp_files(ledger_dir) == []

    before = path.read_bytes()
    ledger2 = fl.Ledger(runs=runs, observations=observations[1:], events=[])
    result2 = claim_identity.assign(ledger2, str(ledger_dir), repo_root=str(repo_root))
    expected = {k: v for k, v in r_ids.items() if k != o1}
    assert dict(field(result2, "ids")) == expected
    assert field(result2, "ids")[o3] == r_ids[o1]
    assert field(result2, "ids")[o6] == r_ids[o1]
    assert path.read_bytes() == before


def test_remove_unknown_id_touches_nothing(tmp_path):
    fl, runs, observations, ids, repo_root, ledger_dir, result, path, data = _setup(tmp_path)
    os.utime(path, ns=(1_600_000_000_000_000_000, 1_600_000_000_000_000_000))
    mtime = os.stat(path).st_mtime_ns

    removed = claim_identity.remove(str(ledger_dir), {"nope"})
    assert removed == 0
    assert path.read_bytes() == data
    assert os.stat(path).st_mtime_ns == mtime
    assert _tmp_files(ledger_dir) == []


def test_remove_with_unreadable_line_raises_and_changes_nothing(tmp_path):
    fl, runs, observations, ids, repo_root, ledger_dir, result, path, data = _setup(tmp_path)
    o1, o2 = ids[0], ids[1]
    lines = data.splitlines(keepends=True)
    lines[1] = b"{not json\n"
    broken = b"".join(lines)
    path.write_bytes(broken)

    with pytest.raises(claim_identity.RegistryError):
        claim_identity.remove(str(ledger_dir), {o2})
    assert path.read_bytes() == broken
    assert _tmp_files(ledger_dir) == []