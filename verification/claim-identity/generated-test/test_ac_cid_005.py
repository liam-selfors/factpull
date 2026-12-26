# hotdocs-criterion: sha256:868609cbd6a36fe364e7ddbd9ae35292d285a5098b922040be621128d71092f2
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
    base = Path(os.getcwd()) / "gen" / "fact-ledger"
    if not base.is_dir():
        gen = next(
            p for p in Path(claim_identity.__file__).resolve().parents if p.name == "gen"
        )
        base = gen / "fact-ledger"
    path = base / "fact_ledger.py"
    if not path.is_file():
        path = base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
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
            "source_id": "docs/report.txt",
            "location": {"start": start, "end": start + 5},
            "quoted_span": name,
            "confidence": 0.9,
        },
    }


def _build_ledger(fl, ledger_dir):
    source_id = "docs/report.txt"
    content_hash = "a" * 64
    rid = fl.run_id(source_id, content_hash, "model-x", "v1", 1, "digest-1")
    run = {
        "run_id": rid,
        "kind": "extract",
        "source_id": source_id,
        "content_hash": content_hash,
        "model": "model-x",
        "prompt_version": "v1",
        "pass_no": 1,
        "output_digest": "digest-1",
        "started_at": "2026-01-01T00:00:00Z",
    }
    names = [
        "Acme Rockets",
        "Bluebird Shipping",
        "Cobalt Mining",
        "Delta Orchards",
        "Ember Textiles",
        "Fjord Fisheries",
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
    fl.append(ledger_dir, [run], observations, [])
    return fl.read(ledger_dir), observations


def test_ac_cid_005_registry_cut_off_bad_and_repeated_lines(tmp_path):
    fl = _fact_ledger()
    ledger_dir = str(tmp_path / "ledger")
    ledger, observations = _build_ledger(fl, ledger_dir)
    assert len(field(ledger, "observations")) == 6

    first = claim_identity.assign(ledger, ledger_dir)
    path = os.path.join(ledger_dir, claim_identity.FILE)
    with open(path, "rb") as f:
        B = f.read()
    lines = B.split(b"\n")
    assert lines[-1] == b""
    lines = [ln + b"\n" for ln in lines[:-1]]
    assert len(lines) == 6
    assert len(lines[-1]) > 15

    # 1. Cut off last line: removed, its observation registered again.
    with open(path, "wb") as f:
        f.write(B[:-15])
    again = claim_identity.assign(ledger, ledger_dir)
    assert again == first
    with open(path, "rb") as f:
        assert f.read() == B

    # 2. Second line not JSON: refused, file unchanged.
    bad = lines[0] + b"{not json\n" + b"".join(lines[2:])
    with open(path, "wb") as f:
        f.write(bad)
    with pytest.raises(claim_identity.RegistryError) as excinfo:
        claim_identity.assign(ledger, ledger_dir)
    expected = (
        "cannot read "
        + path
        + " line 2: not a claim record; restore it from a backup"
        + " or remove the file to number the claims afresh"
    )
    assert str(excinfo.value) == expected
    with open(path, "rb") as f:
        assert f.read() == bad

    # 3. First line repeated at the end: refused, file unchanged.
    repeated = B + lines[0]
    with open(path, "wb") as f:
        f.write(repeated)
    with pytest.raises(claim_identity.RegistryError) as excinfo:
        claim_identity.assign(ledger, ledger_dir)
    o1_id = observations[0]["observation_id"]
    assert str(excinfo.value).endswith(
        "line 7: observation " + o1_id + " is registered twice"
    )
    with open(path, "rb") as f:
        assert f.read() == repeated