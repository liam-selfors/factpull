# hotdocs-criterion: sha256:ec66125c243efaf274b3c471dac9cb67d5d104601e3f2e8f7d49834833c236d1
import hashlib
import importlib.util
import json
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
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fact_ledger")


def _expected_claim_id(observation_id):
    return hashlib.sha256(("claim|" + observation_id).encode("utf-8")).hexdigest()[:16]


def _entity(name, start, end):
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


def _attribute(name, attribute, value, start, end):
    return {
        "kind": "attribute",
        "entity_type": "decision",
        "entity_name": name,
        "attribute": attribute,
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": "s",
            "location": {"start": start, "end": end},
            "quote": value,
            "confidence": 0.9,
        },
    }


def _run(fl, n, started_at):
    rid = fl.run_id("s", "hash" + str(n), "model-x", "v1", 1, "digest" + str(n))
    return {
        "run_id": rid,
        "kind": "extract",
        "source_id": "s",
        "content_hash": "hash" + str(n),
        "model": "model-x",
        "prompt_version": "v1",
        "pass_no": 1,
        "output_digest": "digest" + str(n),
        "started_at": started_at,
    }


def _obs(fl, run, fact):
    return {
        "observation_id": fl.observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": fl.claim_key(fact),
        "fact": fact,
        "message_id": None,
    }


def test_ac_cid_003_assign_joins_one_to_one_by_score(tmp_path):
    fl = _load_fact_ledger()
    repo_root = str(_gen_dir().parent)

    r1 = _run(fl, 1, "2026-01-01T00:00:00Z")
    r2 = _run(fl, 2, "2026-01-02T00:00:00Z")
    r3 = _run(fl, 3, "2026-01-03T00:00:00Z")

    o1 = _obs(fl, r1, _entity("jog-dial for volume", 0, 30))
    o2 = _obs(fl, r1, _attribute("LCD screen", "value", "very small", 100, 120))
    o3 = _obs(fl, r2, _entity("jog-dial as volume control", 10, 40))
    o4 = _obs(fl, r2, _entity("jog dial for volume level", 50, 60))
    o5 = _obs(fl, r2, _attribute("LCD screen", "size", "basic", 100, 120))
    o6 = _obs(fl, r3, _entity("jog-dial for volume", 0, 30))
    observations = [o1, o2, o3, o4, o5, o6]

    ids_in = [o["observation_id"] for o in observations]
    assert len(set(ids_in)) == 6

    ledger = fl.Ledger(runs=[r1, r2, r3], observations=observations, events=[])

    ledger_dir = tmp_path / "ledger"
    ledger_dir.mkdir()

    result = claim_identity.assign(ledger, str(ledger_dir), repo_root=repo_root)

    ids = field(result, "ids")
    keys = field(result, "keys")
    joins = list(field(result, "joins"))

    i1, i2, i3, i4, i5, i6 = ids_in

    assert len(ids) == 6
    assert ids[i1] == _expected_claim_id(i1)
    assert ids[i3] == ids[i1]
    assert ids[i4] == _expected_claim_id(i4)
    assert ids[i4] != ids[i1]
    assert ids[i5] != ids[i2]
    assert ids[i5] not in (ids[i1], ids[i4])
    assert ids[i5] == _expected_claim_id(i5)
    assert ids[i6] == ids[i1]
    assert keys[ids[i1]] == o1["claim_key"]

    assert len(joins) == 1
    join = joins[0]
    assert field(join, "observation_id") == i3
    assert field(join, "rule") == "match"
    assert field(join, "matched") == i1
    assert field(join, "claim_id") == ids[i1]
    assert field(join, "claim_key") == o3["claim_key"]

    path = ledger_dir / "claims.jsonl"
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    assert len(lines) == 6
    assert text.endswith("\n")
    records = [json.loads(line) for line in lines]
    assert [r["observation_id"] for r in records] == ids_in

    rec6 = records[5]
    assert rec6["rule"] == "key"
    assert rec6["matched"] == i1
    assert rec6["claim_id"] == ids[i1]

    assert records[1] == {
        "claim_id": ids[i2],
        "claim_key": o2["claim_key"],
        "matched": None,
        "observation_id": i2,
        "rule": "new",
    }