# hotdocs-criterion: sha256:c8d253e6f279f0c5b97849c846df53779c70d770f5b3648bcd974fdf8e2918f2
"""AC-CID-005: the claim registry survives a cut-off last line and refuses
bad or repeated lines, leaving the file unchanged (R-CID-003)."""

import importlib.util
import os
import sys
from pathlib import Path

import pytest

import claim_identity


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _tool_root():
    gen = next(
        p for p in Path(claim_identity.__file__).resolve().parents if p.name == "gen"
    )
    return gen.parent


def _load_fact_ledger(root):
    base = Path(root) / "gen" / "fact-ledger"
    flat = base / "fact_ledger.py"
    path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fact_ledger")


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
            "source_id": "notes.txt",
            "location": {"start": start, "end": end},
            "span": name,
            "confidence": 0.9,
        },
    }


def _build_ledger(fl):
    rid = fl.run_id("notes.txt", "a" * 64, "model-x", "v1", 1, "digest-1")
    run = {
        "run_id": rid,
        "kind": "extract",
        "source_id": "notes.txt",
        "content_hash": "a" * 64,
        "model": "model-x",
        "prompt_version": "v1",
        "pass_no": 1,
        "output_digest": "digest-1",
        "started_at": "2026-01-01T00:00:00Z",
    }
    names = [
        "Acme Corporation",
        "Globex Industries",
        "Initech Software",
        "Umbrella Holdings",
        "Stark Engineering",
        "Wayne Logistics",
    ]
    observations = []
    for i, name in enumerate(names):
        fact = _fact(name, i * 100, i * 100 + len(name))
        observations.append(
            {
                "observation_id": fl.observation_id(rid, fact),
                "run_id": rid,
                "claim_key": fl.claim_key(fact),
                "fact": fact,
                "message_id": None,
            }
        )
    return fl.Ledger(runs=[run], observations=observations, events=[])


def test_ac_cid_005_registry_recovery_and_refusal(tmp_path):
    root = _tool_root()
    fl = _load_fact_ledger(root)
    ledger = _build_ledger(fl)
    o1 = ledger.observations[0]["observation_id"]

    ledger_dir = str(tmp_path / "ledger")
    os.makedirs(ledger_dir, exist_ok=True)
    claims = os.path.join(ledger_dir, claim_identity.FILE)

    first = claim_identity.assign(ledger, ledger_dir, repo_root=str(root))
    with open(claims, "rb") as fh:
        B = fh.read()
    lines = B.splitlines(keepends=True)
    assert len(lines) == 6
    assert len(field(first, "ids")) == 6

    # A build killed while writing: the last line is cut off.
    with open(claims, "wb") as fh:
        fh.write(B[:-15])
    again = claim_identity.assign(ledger, ledger_dir, repo_root=str(root))
    assert again == first
    with open(claims, "rb") as fh:
        assert fh.read() == B

    # A bad line that is not the last one is refused.
    bad = lines[0] + b"{not json\n" + b"".join(lines[2:])
    with open(claims, "wb") as fh:
        fh.write(bad)
    with pytest.raises(claim_identity.RegistryError) as exc:
        claim_identity.assign(ledger, ledger_dir, repo_root=str(root))
    expected = (
        "cannot read " + claims + " line 2: not a claim record; "
        "restore it from a backup or remove the file to number the claims afresh"
    )
    assert str(exc.value) == expected
    with open(claims, "rb") as fh:
        assert fh.read() == bad

    # A repeated record is refused.
    doubled = B + lines[0]
    with open(claims, "wb") as fh:
        fh.write(doubled)
    with pytest.raises(claim_identity.RegistryError) as exc:
        claim_identity.assign(ledger, ledger_dir, repo_root=str(root))
    assert str(exc.value).endswith(
        "line 7: observation " + o1 + " is registered twice"
    )
    with open(claims, "rb") as fh:
        assert fh.read() == doubled