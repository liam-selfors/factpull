# hotdocs-criterion: sha256:e2fdf6f5c033620b5f6c28f320bf0790e5ae81acd207e307b39fea581f90f06f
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


def _fact_ledger():
    base = _gen_dir() / "fact-ledger"
    flat = base / "fact_ledger.py"
    path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(path, "fact_ledger")


def _evidence(start, end, quote):
    return {
        "source_id": "s",
        "location": {"start": start, "end": end},
        "quote": quote,
        "confidence": 0.9,
    }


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
        "evidence": _evidence(start, end, name),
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
        "evidence": _evidence(start, end, value),
    }


def _run(run_id, started_at):
    return {
        "run_id": run_id,
        "kind": "extract",
        "source_id": "s",
        "content_hash": "0" * 64,
        "model": "m",
        "prompt_version": "p1",
        "pass_no": 1,
        "output_digest": "d-" + run_id,
        "started_at": started_at,
    }


def test_ac_cid_003_assign_matches_one_to_one_by_best_score(tmp_path):
    fl = _fact_ledger()
    repo_root = str(_gen_dir().parent)

    runs = [
        _run("r1", "2026-01-01T00:00:00Z"),
        _run("r2", "2026-01-02T00:00:00Z"),
        _run("r3", "2026-01-03T00:00:00Z"),
    ]
    specs = [
        ("r1", _entity("jog-dial for volume", 0, 30)),
        ("r1", _attribute("LCD screen", "value", "very small", 70, 80)),
        ("r2", _entity("jog-dial as volume control", 10, 40)),
        ("r2", _entity("jog dial for volume level", 50, 60)),
        ("r2", _attribute("LCD screen", "size", "basic", 90, 100)),
        ("r3", _entity("jog-dial for volume", 0, 30)),
    ]
    observations = []
    for run_id, fact in specs:
        observations.append(
            {
                "observation_id": fl.observation_id(run_id, fact),
                "run_id": run_id,
                "claim_key": fl.claim_key(fact),
                "fact": fact,
                "message_id": None,
            }
        )
    o1, o2, o3, o4, o5, o6 = observations
    assert len({o["observation_id"] for o in observations}) == 6

    ledger = fl.Ledger(runs=runs, observations=observations, events=[])
    ledger_dir = tmp_path / "ledger"
    ledger_dir.mkdir()

    result = claim_identity.assign(ledger, str(ledger_dir), repo_root=repo_root)

    ids = field(result, "ids")
    keys = field(result, "keys")
    joins = field(result, "joins")

    oid = lambda o: o["observation_id"]

    assert len(ids) == 6
    assert ids[oid(o1)] == claim_identity.claim_id(oid(o1))
    assert ids[oid(o3)] == ids[oid(o1)]
    assert ids[oid(o4)] == claim_identity.claim_id(oid(o4))
    assert ids[oid(o2)] == claim_identity.claim_id(oid(o2))
    assert ids[oid(o5)] == claim_identity.claim_id(oid(o5))
    assert ids[oid(o5)] != ids[oid(o2)]
    assert ids[oid(o6)] == ids[oid(o1)]
    assert keys[ids[oid(o1)]] == o1["claim_key"]

    joins = list(joins)
    assert len(joins) == 1
    assert field(joins[0], "observation_id") == oid(o3)
    assert field(joins[0], "rule") == "match"
    assert field(joins[0], "matched") == oid(o1)

    text = (ledger_dir / claim_identity.FILE).read_text(encoding="utf-8")
    lines = text.splitlines(keepends=True)
    assert len(lines) == 6
    assert all(line.endswith("\n") for line in lines)
    records = [json.loads(line) for line in lines]
    assert [r["observation_id"] for r in records] == [oid(o) for o in observations]

    r6 = records[5]
    assert r6["rule"] == "key"
    assert r6["matched"] == oid(o1)
    assert r6["claim_id"] == ids[oid(o1)]

    expected_o2 = {
        "claim_id": ids[oid(o2)],
        "claim_key": o2["claim_key"],
        "matched": None,
        "observation_id": oid(o2),
        "rule": "new",
    }
    assert records[1] == expected_o2
    assert lines[1] == json.dumps(expected_o2, ensure_ascii=False, sort_keys=True) + "\n"