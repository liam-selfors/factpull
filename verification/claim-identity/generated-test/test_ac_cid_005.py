# hotdocs-criterion: sha256:29f8a5ed4d855274e2fcd1c2f4bfb8de5fbd2808675840ce5031f791ade6741c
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


def _fact_ledger():
    base = _gen_dir() / "fact-ledger"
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


NAMES = ["Acme", "Globex", "Initech", "Umbrella", "Hooli", "Stark"]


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
            "source_id": "notes.txt",
            "location": {"start": start, "end": start + len(name)},
            "quote": name,
            "confidence": 0.9,
        },
    }


def _build_ledger(fl, ledger_dir):
    rid = fl.run_id("notes.txt", "0" * 64, "model-x", "v1", 1, "digest-1")
    run = {
        "run_id": rid,
        "kind": "extract",
        "source_id": "notes.txt",
        "content_hash": "0" * 64,
        "model": "model-x",
        "prompt_version": "v1",
        "pass_no": 1,
        "output_digest": "digest-1",
        "started_at": "2026-01-01T00:00:00Z",
    }
    observations = []
    pos = 0
    for name in NAMES:
        fact = _fact(name, pos)
        pos += len(name) + 1
        observations.append(
            {
                "observation_id": fl.observation_id(rid, fact),
                "run_id": rid,
                "claim_key": fl.claim_key(fact),
                "fact": fact,
                "message_id": None,
            }
        )
    fl.append(ledger_dir, [run], observations, [])
    return fl.read(ledger_dir), observations


def test_ac_cid_005_registry_cut_bad_and_repeated_lines(tmp_path):
    fl = _fact_ledger()
    repo_root = str(_gen_dir().parent)
    ledger_dir = str(tmp_path / "ledger")
    ledger, observations = _build_ledger(fl, ledger_dir)
    o1 = observations[0]["observation_id"]

    path = os.path.join(ledger_dir, claim_identity.FILE)

    first = claim_identity.assign(ledger, ledger_dir, repo_root=repo_root)
    with open(path, "rb") as f:
        B = f.read()
    lines = B.split(b"\n")[:-1]
    assert len(lines) == len(NAMES)
    assert len(lines[-1]) > 15

    # 1. A build killed while writing: last line cut off.
    with open(path, "wb") as f:
        f.write(B[:-15])
    second = claim_identity.assign(ledger, ledger_dir, repo_root=repo_root)
    assert second == first
    with open(path, "rb") as f:
        assert f.read() == B

    # 2. Second line not a claim record.
    bad_lines = [lines[0], b"{not json"] + lines[2:]
    bad = b"\n".join(bad_lines) + b"\n"
    with open(path, "wb") as f:
        f.write(bad)
    with pytest.raises(claim_identity.RegistryError) as exc:
        claim_identity.assign(ledger, ledger_dir, repo_root=repo_root)
    expected = (
        "cannot read "
        + path
        + " line 2: not a claim record; restore it from a backup"
        + " or remove the file to number the claims afresh"
    )
    assert str(exc.value) == expected
    with open(path, "rb") as f:
        assert f.read() == bad

    # 3. First line repeated at the end.
    repeated = B + lines[0] + b"\n"
    with open(path, "wb") as f:
        f.write(repeated)
    with pytest.raises(claim_identity.RegistryError) as exc:
        claim_identity.assign(ledger, ledger_dir, repo_root=repo_root)
    assert str(exc.value).endswith(
        "line 7: observation " + o1 + " is registered twice"
    )
    with open(path, "rb") as f:
        assert f.read() == repeated