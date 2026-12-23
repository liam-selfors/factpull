# hotdocs-criterion: sha256:d191d8dd0f4ffaca11f14179b05a6ab0bfac127dac8902b0d5502b6d607c66f1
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
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "fact_ledger")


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


def test_ac_cid_003_assign_joins_one_to_one_by_best_score(tmp_path):
    fl = _fact_ledger()
    repo_root = str(_gen_dir().parent)

    runs = [
        _run("r1", "2026-01-01T00:00:01Z"),
        _run("r2", "2026-01-01T00:00:02Z"),
        _run("r3", "2026-01-01T00:00:03Z"),
    ]
    specs = [
        ("o1", "r1", _entity("jog-dial for volume", 0, 30)),
        ("o2", "r1", _attribute("LCD screen", "value", "very small", 100, 110)),
        ("o3", "r2", _entity("jog-dial as volume control", 10, 40)),
        ("o4", "r2", _entity("jog dial for volume level", 50, 60)),
        ("o5", "r2", _attribute("LCD screen", "size", "basic", 100, 110)),
        ("o6", "r3", _entity("jog-dial for volume", 0, 30)),
    ]
    observations = []
    obs = {}
    for name, run, fact in specs:
        record = {
            "observation_id": fl.observation_id(run, fact),
            "run_id": run,
            "claim_key": fl.claim_key(fact),
            "fact": fact,
            "message_id": None,
        }
        observations.append(record)
        obs[name] = record
    assert len({o["observation_id"] for o in observations}) == 6

    ledger = fl.Ledger(runs=runs, observations=observations, events=[])
    ledger_dir = tmp_path / "ledger"
    ledger_dir.mkdir()

    result = claim_identity.assign(ledger, str(ledger_dir), repo_root=repo_root)

    ids = field(result, "ids")
    keys = field(result, "keys")
    joins = list(field(result, "joins"))

    oid = {name: obs[name]["observation_id"] for name in obs}

    assert len(ids) == 6
    assert ids[oid["o1"]] == claim_identity.claim_id(oid["o1"])
    assert ids[oid["o3"]] == ids[oid["o1"]]
    assert ids[oid["o4"]] == claim_identity.claim_id(oid["o4"])
    assert ids[oid["o5"]] != ids[oid["o2"]]
    assert ids[oid["o5"]] not in (ids[oid["o1"]], ids[oid["o4"]])
    assert ids[oid["o6"]] == ids[oid["o1"]]
    assert keys[ids[oid["o1"]]] == obs["o1"]["claim_key"]

    assert len(joins) == 1
    join = joins[0]
    assert field(join, "observation_id") == oid["o3"]
    assert field(join, "rule") == "match"
    assert field(join, "matched") == oid["o1"]
    assert field(join, "claim_id") == ids[oid["o1"]]

    path = ledger_dir / claim_identity.FILE
    assert path.name == "claims.jsonl"
    with open(path, "r", encoding="utf-8", newline="") as handle:
        text = handle.read()
    lines = text.split("\n")
    assert lines[-1] == ""
    lines = lines[:-1]
    assert len(lines) == 6
    records = [json.loads(line) for line in lines]
    assert [r["observation_id"] for r in records] == [o["observation_id"] for o in observations]

    rec6 = records[5]
    assert rec6["rule"] == "key"
    assert rec6["matched"] == oid["o1"]
    assert rec6["claim_id"] == ids[oid["o1"]]

    expected_o2 = {
        "claim_id": ids[oid["o2"]],
        "claim_key": obs["o2"]["claim_key"],
        "matched": None,
        "observation_id": oid["o2"],
        "rule": "new",
    }
    assert records[1] == expected_o2
    assert lines[1] == json.dumps(expected_o2, ensure_ascii=False, sort_keys=True)