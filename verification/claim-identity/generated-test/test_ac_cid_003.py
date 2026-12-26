# hotdocs-criterion: sha256:ec7c8c5441112b73cc86b929dca5ce74128e0ab3a8900bb9354ad4ac4fb81049
import importlib.util
import json
import sys
from pathlib import Path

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
    gen = next(p for p in Path(claim_identity.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def _fact_ledger():
    base = _tool_root() / "gen" / "fact-ledger"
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
            "location": {},
            "quote": value,
            "confidence": 0.9,
        },
    }


def _run(rid, started_at):
    return {
        "run_id": rid,
        "kind": "extract",
        "source_id": "s",
        "content_hash": "0" * 64,
        "model": "m",
        "prompt_version": "1",
        "pass_no": 1,
        "output_digest": "d-" + rid,
        "started_at": started_at,
    }


def test_ac_cid_003_assign_matches_one_to_one_by_best_score(tmp_path):
    fl = _fact_ledger()
    runs = [
        _run("r1", "2026-01-01T00:00:00Z"),
        _run("r2", "2026-01-02T00:00:00Z"),
        _run("r3", "2026-01-03T00:00:00Z"),
    ]
    specs = [
        ("o1", "r1", _entity("jog-dial for volume", 0, 30)),
        ("o2", "r1", _attribute("LCD screen", "value", "very small")),
        ("o3", "r2", _entity("jog-dial as volume control", 10, 40)),
        ("o4", "r2", _entity("jog dial for volume level", 50, 60)),
        ("o5", "r2", _attribute("LCD screen", "size", "basic")),
        ("o6", "r3", _entity("jog-dial for volume", 0, 30)),
    ]
    obs = {}
    observations = []
    for label, rid, fact in specs:
        record = {
            "observation_id": fl.observation_id(rid, fact),
            "run_id": rid,
            "claim_key": fl.claim_key(fact),
            "fact": fact,
            "message_id": None,
        }
        obs[label] = record
        observations.append(record)
    assert len({o["observation_id"] for o in observations}) == 6

    ledger = fl.Ledger(runs=runs, observations=observations, events=[])
    ledger_dir = tmp_path / "ledger"
    ledger_dir.mkdir()

    result = claim_identity.assign(ledger, str(ledger_dir), repo_root=str(_tool_root()))

    ids = field(result, "ids")
    keys = field(result, "keys")
    joins = field(result, "joins")

    def oid(label):
        return obs[label]["observation_id"]

    assert len(ids) == 6
    assert ids[oid("o1")] == claim_identity.claim_id(oid("o1"))
    assert ids[oid("o3")] == ids[oid("o1")]
    assert ids[oid("o4")] == claim_identity.claim_id(oid("o4"))
    assert ids[oid("o5")] == claim_identity.claim_id(oid("o5"))
    assert ids[oid("o5")] != ids[oid("o2")]
    assert ids[oid("o6")] == ids[oid("o1")]
    assert keys[ids[oid("o1")]] == obs["o1"]["claim_key"]

    joins = list(joins)
    assert len(joins) == 1
    join = joins[0]
    assert field(join, "observation_id") == oid("o3")
    assert field(join, "rule") == "match"
    assert field(join, "matched") == oid("o1")
    assert field(join, "claim_id") == ids[oid("o1")]

    path = ledger_dir / claim_identity.FILE
    text = path.read_text(encoding="utf-8")
    lines = text.split("\n")
    assert lines[-1] == ""
    lines = lines[:-1]
    assert len(lines) == 6
    records = [json.loads(line) for line in lines]
    assert [r["observation_id"] for r in records] == [o["observation_id"] for o in observations]

    by_obs = {r["observation_id"]: r for r in records}
    o6_record = by_obs[oid("o6")]
    assert o6_record["rule"] == "key"
    assert o6_record["matched"] == oid("o1")
    assert o6_record["claim_id"] == ids[oid("o1")]

    expected_o2 = {
        "claim_id": ids[oid("o2")],
        "claim_key": obs["o2"]["claim_key"],
        "matched": None,
        "observation_id": oid("o2"),
        "rule": "new",
    }
    assert by_obs[oid("o2")] == expected_o2
    assert lines[1] == json.dumps(expected_o2, ensure_ascii=False, sort_keys=True)