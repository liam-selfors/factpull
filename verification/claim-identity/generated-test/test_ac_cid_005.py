# hotdocs-criterion: sha256:a5c48731f327fb42bcb01742d3eac9e272986dbff98465dd71c94c7b0c874a33
import importlib.util
import json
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


def _fact_ledger():
    gen = next(p for p in Path(claim_identity.__file__).resolve().parents if p.name == "gen")
    base = Path(os.getcwd()) / "gen" / "fact-ledger"
    if not base.is_dir():
        base = gen / "fact-ledger"
    path = base / "fact_ledger.py"
    if not path.is_file():
        path = base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fact_ledger")


def _evidence(start, end, quote):
    return {
        "source_id": "notes.txt",
        "location": {"start": start, "end": end},
        "quote": quote,
        "confidence": 0.9,
    }


def _entity(name, start, end):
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
        "evidence": _evidence(start, end, name),
    }


def _attribute(name, attribute, value, start, end):
    return {
        "kind": "attribute",
        "entity_type": "company",
        "entity_name": name,
        "attribute": attribute,
        "value": value,
        "value_type": "integer",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": _evidence(start, end, name + " " + str(value)),
    }


def _relationship(name, relation, target, start, end):
    return {
        "kind": "relationship",
        "entity_type": "company",
        "entity_name": name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": "product",
        "target_name": target,
        "relation": relation,
        "evidence": _evidence(start, end, name + " " + relation + " " + target),
    }


def _build_ledger(fl, ledger_dir):
    runs = []
    observations = []
    run_facts = [
        (
            "digest-a",
            "2026-01-01T00:00:00Z",
            [
                _entity("Acme Corp", 0, 9),
                _attribute("Acme Corp", "founded", 1999, 10, 30),
                _relationship("Acme Corp", "makes", "Widget", 31, 50),
            ],
        ),
        (
            "digest-b",
            "2026-01-02T00:00:00Z",
            [
                _entity("ACME  corp", 0, 9),
                _attribute("Acme Corp", "founded year", 1999, 12, 30),
                _entity("Beta Industries", 60, 75),
            ],
        ),
    ]
    for digest, started, facts in run_facts:
        rid = fl.run_id("notes.txt", "a" * 64, "model-x", "v1", 1, digest)
        runs.append(
            {
                "run_id": rid,
                "kind": "extract",
                "source_id": "notes.txt",
                "content_hash": "a" * 64,
                "model": "model-x",
                "prompt_version": "v1",
                "pass_no": 1,
                "output_digest": digest,
                "started_at": started,
            }
        )
        for i, fact in enumerate(facts):
            observations.append(
                {
                    "observation_id": fl.observation_id(rid, fact),
                    "run_id": rid,
                    "claim_key": fl.claim_key(fact),
                    "fact": fact,
                    "message_id": digest + "-m" + str(i),
                }
            )
    fl.append(ledger_dir, runs, observations, [])
    return fl.read(ledger_dir)


def test_ac_cid_005_registry_recovery_and_refusal(tmp_path):
    fl = _fact_ledger()
    ledger_dir = str(tmp_path / "ledger")
    ledger = _build_ledger(fl, ledger_dir)
    assert len(ledger.observations) == 6

    first = claim_identity.assign(ledger, ledger_dir)
    path = os.path.join(ledger_dir, claim_identity.FILE)
    with open(path, "rb") as f:
        b = f.read()
    lines = b.split(b"\n")
    assert lines[-1] == b""
    assert len(lines) - 1 == 6
    assert len(lines[-2]) > 15

    # 1. A build killed while writing: cut-off last line.
    with open(path, "wb") as f:
        f.write(b[:-15])
    again = claim_identity.assign(ledger, ledger_dir)
    assert again == first
    with open(path, "rb") as f:
        assert f.read() == b

    # 2. Second line is not a claim record.
    full_lines = b.splitlines(keepends=True)
    bad = full_lines[0] + b"{not json\n" + b"".join(full_lines[2:])
    with open(path, "wb") as f:
        f.write(bad)
    with pytest.raises(claim_identity.RegistryError) as exc:
        claim_identity.assign(ledger, ledger_dir)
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
    o1 = json.loads(full_lines[0].decode("utf-8"))["observation_id"]
    dup = b + full_lines[0]
    with open(path, "wb") as f:
        f.write(dup)
    with pytest.raises(claim_identity.RegistryError) as exc:
        claim_identity.assign(ledger, ledger_dir)
    assert str(exc.value).endswith(
        "line 7: observation " + o1 + " is registered twice"
    )
    with open(path, "rb") as f:
        assert f.read() == dup