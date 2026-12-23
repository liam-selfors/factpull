# hotdocs-criterion: sha256:837f4b524a9917f67e4a114fa1cc47a4b191b23e5000a3637f5c8fb3e0d220a0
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


def _fact_ledger():
    gen = next(p for p in Path(claim_identity.__file__).resolve().parents if p.name == "gen")
    base = gen / "fact-ledger"
    path = base / "fact_ledger.py" if (base / "fact_ledger.py").is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fact_ledger")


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


def _expected_claim_id(observation_id):
    return hashlib.sha256(("claim|" + observation_id).encode("utf-8")).hexdigest()[:16]


def test_ac_cid_003_assign_joins_one_to_one_by_best_score(tmp_path):
    fl = _fact_ledger()

    runs = []
    run_ids = []
    for i in range(1, 4):
        digest = "digest" + str(i)
        rid = fl.run_id("s", "hash" + str(i), "model", "v1", 1, digest)
        run_ids.append(rid)
        runs.append({
            "run_id": rid,
            "kind": "extract",
            "source_id": "s",
            "content_hash": "hash" + str(i),
            "model": "model",
            "prompt_version": "v1",
            "pass_no": 1,
            "output_digest": digest,
            "started_at": "2026-01-01T00:00:0" + str(i) + "Z",
        })
    r1, r2, r3 = run_ids

    specs = [
        (r1, _entity("jog-dial for volume", 0, 30)),
        (r1, _attribute("LCD screen", "value", "very small", 100, 110)),
        (r2, _entity("jog-dial as volume control", 10, 40)),
        (r2, _entity("jog dial for volume level", 50, 60)),
        (r2, _attribute("LCD screen", "size", "basic", 200, 210)),
        (r3, _entity("jog-dial for volume", 0, 30)),
    ]
    observations = []
    for rid, fact in specs:
        observations.append({
            "observation_id": fl.observation_id(rid, fact),
            "run_id": rid,
            "claim_key": fl.claim_key(fact),
            "fact": fact,
            "message_id": None,
        })
    oids = [o["observation_id"] for o in observations]
    assert len(set(oids)) == 6
    o1, o2, o3, o4, o5, o6 = oids

    ledger = fl.Ledger(runs=runs, observations=observations, events=[])
    ledger_dir = tmp_path / "ledger"
    ledger_dir.mkdir()

    result = claim_identity.assign(ledger, str(ledger_dir))
    ids = field(result, "ids")
    keys = field(result, "keys")
    joins = list(field(result, "joins"))

    assert len(ids) == 6
    assert ids[o1] == claim_identity.claim_id(o1)
    assert ids[o1] == _expected_claim_id(o1)
    assert ids[o3] == ids[o1]
    assert ids[o4] == claim_identity.claim_id(o4)
    assert ids[o4] == _expected_claim_id(o4)
    assert ids[o4] != ids[o1]
    assert ids[o5] != ids[o2]
    assert ids[o5] not in (ids[o1], ids[o4])
    assert ids[o5] == _expected_claim_id(o5)
    assert ids[o2] == _expected_claim_id(o2)
    assert ids[o6] == ids[o1]
    assert keys[ids[o1]] == observations[0]["claim_key"]

    assert len(joins) == 1
    join = joins[0]
    assert field(join, "observation_id") == o3
    assert field(join, "rule") == "match"
    assert field(join, "matched") == o1
    assert field(join, "claim_id") == ids[o1]

    path = ledger_dir / claim_identity.FILE
    assert claim_identity.FILE == "claims.jsonl"
    raw = path.read_bytes().decode("utf-8")
    assert raw.endswith("\n")
    lines = raw.split("\n")[:-1]
    assert len(lines) == 6
    records = [json.loads(line) for line in lines]
    assert [r["observation_id"] for r in records] == oids
    for line, rec in zip(lines, records):
        assert line == json.dumps(rec, ensure_ascii=False, sort_keys=True)
        assert rec["claim_id"] == ids[rec["observation_id"]]

    rec6 = records[5]
    assert rec6["rule"] == "key"
    assert rec6["matched"] == o1
    assert rec6["claim_id"] == ids[o1]

    assert records[1] == {
        "claim_id": ids[o2],
        "claim_key": observations[1]["claim_key"],
        "matched": None,
        "observation_id": o2,
        "rule": "new",
    }