# hotdocs-criterion: sha256:3dfa9226c3fd2cbc21e80fe67403684cd2844601fe6d13a363c3813368aa2296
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


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _fact_ledger_path():
    candidates = [Path.cwd() / "gen" / "fact-ledger"]
    gen = next(
        (p for p in Path(claim_identity.__file__).resolve().parents if p.name == "gen"),
        None,
    )
    if gen is not None:
        candidates.append(gen / "fact-ledger")
    for base in candidates:
        if (base / "fact_ledger.py").is_file():
            return base / "fact_ledger.py"
        if (base / "fact_ledger" / "__init__.py").is_file():
            return base / "fact_ledger" / "__init__.py"
    raise RuntimeError("fact-ledger not found")


def _fact_ledger():
    path = _fact_ledger_path()
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fact_ledger")


def dumps(record):
    return json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n"


def entity_fact():
    return {
        "kind": "entity",
        "entity_type": "project",
        "entity_name": "Alpha",
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": "s",
            "location": {"start": 0, "end": 5},
            "quote": "Alpha",
            "confidence": 1,
        },
    }


def run_record(run_id, digest):
    return {
        "run_id": run_id,
        "kind": "extract",
        "source_id": "s",
        "content_hash": "h",
        "model": "m",
        "prompt_version": "p1",
        "pass_no": 1,
        "output_digest": digest,
        "started_at": "2026-01-01T00:00:00Z",
    }


def build_ledger(d):
    fl = _fact_ledger()
    fact = entity_fact()
    key = fl.claim_key(fact)
    runs = [run_record("r1", "d1"), run_record("r2", "d2")]
    observations = [
        {"observation_id": "o1", "run_id": "r1", "claim_key": key, "fact": fact, "message_id": None},
        {"observation_id": "o2", "run_id": "r2", "claim_key": key, "fact": entity_fact(), "message_id": None},
    ]
    fl.append(str(d), runs, observations, [])
    ledger = fl.read(str(d))
    return ledger, key


def record_o1(key):
    return {
        "observation_id": "o1",
        "claim_id": claim_identity.claim_id("o1"),
        "claim_key": key,
        "rule": "new",
        "matched": None,
    }


def record_o2_valid(key):
    return {
        "observation_id": "o2",
        "claim_id": claim_identity.claim_id("o1"),
        "claim_key": key,
        "rule": "key",
        "matched": "o1",
    }


def test_bad_middle_line_raises_and_leaves_file_unchanged(tmp_path):
    d = tmp_path / "ledger"
    ledger, key = build_ledger(d)
    path = d / claim_identity.FILE
    content = (
        dumps(record_o1(key))
        + '{"observation_id": "o2", "claim_id": "c2"}'
        + "\n"
        + dumps(record_o2_valid(key))
    )
    path.write_bytes(content.encode("utf-8"))
    before = path.read_bytes()

    with pytest.raises(claim_identity.RegistryError) as info:
        claim_identity.assign(ledger, str(d))

    expected = (
        "cannot read "
        + str(d)
        + "/claims.jsonl line 2: not a claim record; restore it from a backup "
        + "or remove the file to number the claims afresh"
    )
    assert str(info.value) == expected
    assert path.read_bytes() == before


def test_cut_off_last_line_is_removed_and_registered_again(tmp_path):
    d = tmp_path / "ledger"
    ledger, key = build_ledger(d)
    path = d / claim_identity.FILE
    path.write_bytes(dumps(record_o1(key)).rstrip("\n").encode("utf-8"))

    result = claim_identity.assign(ledger, str(d))

    text = path.read_bytes().decode("utf-8")
    lines = text.splitlines(keepends=True)
    assert len(lines) == 2
    first = json.loads(lines[0])
    second = json.loads(lines[1])
    assert lines[0] == dumps(first)
    assert lines[1] == dumps(second)
    assert first == record_o1(key)
    assert second["observation_id"] == "o2"
    assert second == record_o2_valid(key)
    assert text == dumps(record_o1(key)) + dumps(record_o2_valid(key))

    ids = field(result, "ids")
    assert ids == {
        "o1": claim_identity.claim_id("o1"),
        "o2": claim_identity.claim_id("o1"),
    }


def attribute_obs(obs_id, run_id, key, location):
    return {
        "observation_id": obs_id,
        "run_id": run_id,
        "claim_key": key,
        "fact": {
            "kind": "attribute",
            "entity_type": "project",
            "entity_name": "Alpha",
            "attribute": "cost",
            "value": "10",
            "value_type": "string",
            "target_type": None,
            "target_name": None,
            "relation": None,
            "evidence": {
                "source_id": "s",
                "location": location,
                "quote": "cost 10",
                "confidence": 1,
            },
        },
        "message_id": None,
    }


def test_score_counts_span_overlap_only_with_both_bounds():
    sources = {"rx": "s", "ry": "s"}
    x = attribute_obs("x", "rx", "k1", {"start": 0, "end": 5})
    y = attribute_obs("y", "ry", "k2", {"start": 0, "end": 5})
    assert claim_identity.score(x, y, sources) == 4

    x_open = attribute_obs("x", "rx", "k1", {"start": 0, "end": None})
    assert claim_identity.score(x_open, y, sources) == 3