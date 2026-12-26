# hotdocs-criterion: sha256:994ce886ffcc1f5e212a960a25985443882e1b6156568bf15174ab985ae9078c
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
    return load_module(str(path), "fact_ledger")


def _evidence(start, end):
    return {
        "source_id": "s",
        "location": {"start": start, "end": end},
        "quote": "q",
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
        "evidence": _evidence(start, end),
    }


def _attribute(name, attribute, value):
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
            "location": {"start": None, "end": None},
            "quote": "q",
            "confidence": 0.9,
        },
    }


def _run(run_id, started_at):
    return {
        "run_id": run_id,
        "kind": "extract",
        "source_id": "s",
        "content_hash": "0" * 64,
        "model": "m",
        "prompt_version": "1",
        "pass_no": 1,
        "output_digest": "d-" + run_id,
        "started_at": started_at,
    }


def test_ac_cid_003_assign_matching_and_records(tmp_path):
    fl = _fact_ledger()
    repo_root = str(_gen_dir().parent)

    runs = [
        _run("r1", "2026-01-01T00:00:01Z"),
        _run("r2", "2026-01-01T00:00:02Z"),
        _run("r3", "2026-01-01T00:00:03Z"),
    ]
    specs = [
        ("r1", _entity("jog-dial for volume", 0, 30)),
        ("r1", _attribute("LCD screen", "value", "very small")),
        ("r2", _entity("jog-dial as volume control", 10, 40)),
        ("r2", _entity("jog dial for volume level", 50, 60)),
        ("r2", _attribute("LCD screen", "size", "basic")),
        ("r3", _entity("jog-dial for volume", 0, 30)),
    ]
    observations = []
    for run_id, fact in specs:
        observations.append({
            "observation_id": fl.observation_id(run_id, fact),
            "run_id": run_id,
            "claim_key": fl.claim_key(fact),
            "fact": fact,
            "message_id": None,
        })
    # o1 and o6 have the same fact but different runs, so distinct ids
    assert len({o["observation_id"] for o in observations}) == 6

    ledger = fl.Ledger(runs=runs, observations=observations, events=[])
    ledger_dir = tmp_path / "ledger"
    ledger_dir.mkdir()

    result = claim_identity.assign(ledger, str(ledger_dir), repo_root=repo_root)

    ids = field(result, "ids")
    keys = field(result, "keys")
    joins = field(result, "joins")

    o1, o2, o3, o4, o5, o6 = [o["observation_id"] for o in observations]

    assert len(ids) == 6
    assert ids[o1] == claim_identity.claim_id(o1)
    assert ids[o3] == ids[o1]
    assert ids[o4] == claim_identity.claim_id(o4)
    assert ids[o5] != ids[o2]
    assert ids[o5] not in (ids[o1], ids[o2], ids[o4])
    assert ids[o5] == claim_identity.claim_id(o5)
    assert ids[o2] == claim_identity.claim_id(o2)
    assert ids[o6] == ids[o1]
    assert keys[ids[o1]] == observations[0]["claim_key"]

    joins = list(joins)
    assert len(joins) == 1
    j = joins[0]
    assert field(j, "observation_id") == o3
    assert field(j, "rule") == "match"
    assert field(j, "matched") == o1
    assert field(j, "claim_id") == ids[o1]

    path = ledger_dir / claim_identity.FILE
    assert path.is_file()
    text = path.read_text(encoding="utf-8")
    assert text.endswith("\n")
    lines = text.split("\n")[:-1]
    assert len(lines) == 6
    records = [json.loads(line) for line in lines]
    assert [r["observation_id"] for r in records] == [o1, o2, o3, o4, o5, o6]
    for r, o in zip(records, observations):
        assert r["claim_id"] == ids[o["observation_id"]]
        assert r["claim_key"] == o["claim_key"]

    r6 = records[5]
    assert r6["rule"] == "key"
    assert r6["matched"] == o1

    expected_o2 = {
        "claim_id": ids[o2],
        "claim_key": observations[1]["claim_key"],
        "matched": None,
        "observation_id": o2,
        "rule": "new",
    }
    assert records[1] == expected_o2
    assert lines[1] == json.dumps(expected_o2, ensure_ascii=False, sort_keys=True)

    assert records[0]["rule"] == "new" and records[0]["matched"] is None
    assert records[2]["rule"] == "match" and records[2]["matched"] == o1
    assert records[3]["rule"] == "new" and records[3]["matched"] is None
    assert records[4]["rule"] == "new" and records[4]["matched"] is None