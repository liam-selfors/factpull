# hotdocs-criterion: sha256:b5cd77098b42a8d39b2d4d8bfe0d5b2847b2babeed855c6ee355946bcf8d34bb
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


def _gen_dir():
    return next(p for p in Path(claim_identity.__file__).resolve().parents if p.name == "gen")


def _load_fact_ledger():
    base = _gen_dir() / "fact-ledger"
    flat = base / "fact_ledger.py"
    path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fact_ledger")


def _fact(name, start):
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
            "source_id": "docs/a.txt",
            "location": {"start": start, "end": start + len(name)},
            "quoted_span": name,
            "confidence": 0.9,
        },
    }


def _build_ledger(fl):
    rid = fl.run_id("docs/a.txt", "a" * 64, "model-x", "v1", 1, "digest-1")
    runs = [
        {
            "run_id": rid,
            "kind": "extract",
            "source_id": "docs/a.txt",
            "content_hash": "a" * 64,
            "model": "model-x",
            "prompt_version": "v1",
            "pass_no": 1,
            "output_digest": "digest-1",
            "started_at": "2026-01-01T00:00:00Z",
        }
    ]
    names = [
        "Acme Corporation",
        "Globex Industries",
        "Initech Software",
        "Umbrella Holdings",
        "Stark Manufacturing",
        "Wayne Enterprises",
    ]
    observations = []
    for i, name in enumerate(names):
        fact = _fact(name, i * 100)
        observations.append(
            {
                "observation_id": fl.observation_id(rid, fact),
                "run_id": rid,
                "claim_key": fl.claim_key(fact),
                "fact": fact,
                "message_id": None,
            }
        )
    return fl.Ledger(runs=runs, observations=observations, events=[])


def test_ac_cid_005_registry_recovery_and_refusals(tmp_path):
    fl = _load_fact_ledger()
    repo_root = str(_gen_dir().parent)
    ledger = _build_ledger(fl)
    o1 = ledger.observations[0]["observation_id"]

    ledger_dir = str(tmp_path / "ledger")
    os.makedirs(ledger_dir)
    path = os.path.join(ledger_dir, "claims.jsonl")

    first = claim_identity.assign(ledger, ledger_dir, repo_root=repo_root)
    with open(path, "rb") as f:
        b = f.read()
    lines = b.splitlines(keepends=True)
    assert len(lines) == 6
    assert len(lines[-1]) > 15

    # A build killed while writing: last line cut off.
    with open(path, "wb") as f:
        f.write(b[:-15])
    second = claim_identity.assign(ledger, ledger_dir, repo_root=repo_root)
    assert second == first
    assert field(second, "ids") == field(first, "ids")
    with open(path, "rb") as f:
        assert f.read() == b

    # A bad line that is not the last one.
    bad = lines[0] + b"{not json\n" + b"".join(lines[2:])
    with open(path, "wb") as f:
        f.write(bad)
    with pytest.raises(claim_identity.RegistryError) as info:
        claim_identity.assign(ledger, ledger_dir, repo_root=repo_root)
    expected = (
        "cannot read " + path + " line 2: not a claim record; restore it from a backup"
        + " or remove the file to number the claims afresh"
    )
    assert str(info.value) == expected
    with open(path, "rb") as f:
        assert f.read() == bad

    # An observation registered twice.
    dup = b + lines[0]
    with open(path, "wb") as f:
        f.write(dup)
    with pytest.raises(claim_identity.RegistryError) as info:
        claim_identity.assign(ledger, ledger_dir, repo_root=repo_root)
    assert str(info.value).endswith(
        "line 7: observation " + o1 + " is registered twice"
    )
    with open(path, "rb") as f:
        assert f.read() == dup