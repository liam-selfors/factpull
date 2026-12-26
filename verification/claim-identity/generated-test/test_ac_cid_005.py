# hotdocs-criterion: sha256:5f9d7f1fe769d9efd40dd135f570ce66e77a5b5a86a5d9f9ca0667db0e305d21
"""AC-CID-005: the registry is append only, a cut-off last line is re-registered,
and any other bad or repeated line is refused with RegistryError, file unchanged."""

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
    path = base / "fact_ledger.py"
    if not path.is_file():
        path = base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fact_ledger")


def _fact(kind, entity_type, entity_name, source_id, start, end,
          attribute=None, value=None, value_type=None,
          target_type=None, target_name=None, relation=None):
    return {
        "kind": kind,
        "entity_type": entity_type,
        "entity_name": entity_name,
        "attribute": attribute,
        "value": value,
        "value_type": value_type,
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
    runs = []
    observations = []
    specs = [
        ("a.txt", [
            _fact("entity", "company", "Acme Corp", "a.txt", 0, 9),
            _fact("attribute", "company", "Acme Corp", "a.txt", 10, 30,
                  attribute="founded", value="1999", value_type="string"),
            _fact("entity", "person", "Bob Smith", "a.txt", 40, 49),
        ]),
        ("b.txt", [
            _fact("entity", "company", "Globex", "b.txt", 0, 6),
            _fact("relationship", "person", "Jane Doe", "b.txt", 10, 40,
                  target_type="company", target_name="Globex", relation="works_at"),
            _fact("entity", "city", "Springfield Gardens", "b.txt", 50, 69),
        ]),
    ]
    for i, (source_id, facts) in enumerate(specs):
        content_hash = ("%064x" % (i + 1))
        rid = fl.run_id(source_id, content_hash, "model-x", "v1", 1, "digest" + str(i))
        runs.append({
            "run_id": rid,
            "kind": "extract",
            "source_id": source_id,
            "content_hash": content_hash,
            "model": "model-x",
            "prompt_version": "v1",
            "pass_no": 1,
            "output_digest": "digest" + str(i),
            "started_at": "2026-01-0" + str(i + 1) + "T00:00:00Z",
        })
        for fact in facts:
            observations.append({
                "observation_id": fl.observation_id(rid, fact),
                "run_id": rid,
                "claim_key": fl.claim_key(fact),
                "fact": fact,
                "message_id": None,
            })
    return fl.Ledger(runs=runs, observations=observations, events=[])


def test_ac_cid_005_registry_cut_off_bad_and_repeated_lines(tmp_path):
    fl = _fact_ledger()
    ledger = _build_ledger(fl)
    o1 = ledger.observations[0]["observation_id"]

    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    ledger_dir = str(tmp_path / "ledger")
    os.makedirs(ledger_dir)
    path = os.path.join(ledger_dir, claim_identity.FILE)

    first = claim_identity.assign(ledger, ledger_dir, repo_root=str(repo_root))
    with open(path, "rb") as f:
        B = f.read()
    lines = B.splitlines(keepends=True)
    assert len(lines) == 6
    assert len(lines[-1]) > 15

    # A build killed while writing: last line cut off.
    with open(path, "wb") as f:
        f.write(B[:-15])
    second = claim_identity.assign(ledger, ledger_dir, repo_root=str(repo_root))
    assert second == first
    assert field(second, "ids") == field(first, "ids")
    with open(path, "rb") as f:
        assert f.read() == B

    # Second line not a claim record.
    bad = lines[0] + b"{not json\n" + b"".join(lines[2:])
    with open(path, "wb") as f:
        f.write(bad)
    with pytest.raises(claim_identity.RegistryError) as exc:
        claim_identity.assign(ledger, ledger_dir, repo_root=str(repo_root))
    expected = ("cannot read " + path + " line 2: not a claim record; restore it from a backup"
                + " or remove the file to number the claims afresh")
    assert str(exc.value) == expected
    with open(path, "rb") as f:
        assert f.read() == bad

    # First line repeated at the end.
    repeated = B + lines[0]
    with open(path, "wb") as f:
        f.write(repeated)
    with pytest.raises(claim_identity.RegistryError) as exc2:
        claim_identity.assign(ledger, ledger_dir, repo_root=str(repo_root))
    assert str(exc2.value).endswith("line 7: observation " + o1 + " is registered twice")
    with open(path, "rb") as f:
        assert f.read() == repeated