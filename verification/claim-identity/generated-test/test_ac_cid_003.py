# hotdocs-criterion: sha256:0aee811b4904c446bd2e97d6162cacbae257d7ce1262b5a18f46777f6eab5835
import dataclasses
import hashlib
import importlib.util
import json
import os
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


def find_gen():
    try:
        here = Path(claim_identity.__file__).resolve()
    except Exception:
        return None
    for p in here.parents:
        if p.name == "gen":
            return p
    return None


def find_fact_ledger_path(repo_root):
    candidates = []
    if repo_root is not None:
        candidates.append(Path(repo_root) / "gen" / "fact-ledger")
    gen = find_gen()
    if gen is not None:
        candidates.append(gen / "fact-ledger")
    for base in candidates:
        flat = base / "fact_ledger.py"
        if flat.is_file():
            return flat
        pkg = base / "fact_ledger" / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


def get_ledger_class(repo_root):
    path = find_fact_ledger_path(repo_root)
    if path is not None:
        existing = sys.modules.get("fact_ledger")
        if existing is not None and getattr(existing, "__file__", None):
            try:
                if Path(existing.__file__).resolve() == path.resolve():
                    return existing.Ledger
            except Exception:
                pass
        try:
            return load_module(str(path), "fact_ledger").Ledger
        except Exception:
            pass

    @dataclasses.dataclass(eq=True)
    class Ledger:
        runs: list
        observations: list
        events: list

    return Ledger


def normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def claim_key(fact):
    kind = fact["kind"]
    if kind == "entity":
        parts = ["entity", fact["entity_type"], normalize(fact["entity_name"])]
    elif kind == "attribute":
        parts = ["attribute", fact["entity_type"], normalize(fact["entity_name"]),
                 normalize(fact["attribute"])]
    else:
        parts = ["relationship", fact["entity_type"], normalize(fact["entity_name"]),
                 normalize(fact["relation"]), fact["target_type"],
                 normalize(fact["target_name"])]
    return "|".join(parts)


def make_run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    text = "|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest])
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def make_observation_id(run_id, fact):
    text = run_id + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def entity_fact(name, start, end):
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
            "quoted_span": name,
            "confidence": 0.9,
        },
    }


def attribute_fact(name, attribute, value):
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
            "quoted_span": value,
            "confidence": 0.9,
        },
    }


def expected_claim_id(observation_id):
    return hashlib.sha256(("claim|" + observation_id).encode("utf-8")).hexdigest()[:16]


def test_ac_cid_003_assign_joins_one_to_one_by_best_score(tmp_path):
    gen = find_gen()
    repo_root = str(gen.parent) if gen is not None else os.getcwd()
    Ledger = get_ledger_class(repo_root)

    runs = []
    for i, digest in enumerate(["d1", "d2", "d3"], start=1):
        rid = make_run_id("s", "h" + str(i), "m", "p1", 1, digest)
        runs.append({
            "run_id": rid,
            "kind": "extract",
            "source_id": "s",
            "content_hash": "h" + str(i),
            "model": "m",
            "prompt_version": "p1",
            "pass_no": 1,
            "output_digest": digest,
            "started_at": "2026-01-01T00:00:0" + str(i) + "Z",
        })
    r1, r2, r3 = (r["run_id"] for r in runs)

    specs = [
        (r1, entity_fact("jog-dial for volume", 0, 30)),
        (r1, attribute_fact("LCD screen", "value", "very small")),
        (r2, entity_fact("jog-dial as volume control", 10, 40)),
        (r2, entity_fact("jog dial for volume level", 50, 60)),
        (r2, attribute_fact("LCD screen", "size", "basic")),
        (r3, entity_fact("jog-dial for volume", 0, 30)),
    ]
    observations = []
    for rid, fact in specs:
        observations.append({
            "observation_id": make_observation_id(rid, fact),
            "run_id": rid,
            "claim_key": claim_key(fact),
            "fact": fact,
            "message_id": None,
        })
    o1, o2, o3, o4, o5, o6 = observations
    assert len({o["observation_id"] for o in observations}) == 6

    ledger = Ledger(runs=runs, observations=observations, events=[])
    ledger_dir = tmp_path / "ledger"
    ledger_dir.mkdir()

    result = claim_identity.assign(ledger, str(ledger_dir), repo_root=repo_root)
    ids = field(result, "ids")
    keys = field(result, "keys")
    joins = field(result, "joins")

    def oid(o):
        return o["observation_id"]

    assert len(ids) == 6
    assert ids[oid(o1)] == claim_identity.claim_id(oid(o1))
    assert ids[oid(o1)] == expected_claim_id(oid(o1))
    assert ids[oid(o3)] == ids[oid(o1)]
    assert ids[oid(o4)] == claim_identity.claim_id(oid(o4))
    assert ids[oid(o4)] == expected_claim_id(oid(o4))
    assert ids[oid(o2)] == expected_claim_id(oid(o2))
    assert ids[oid(o5)] != ids[oid(o2)]
    assert ids[oid(o5)] == expected_claim_id(oid(o5))
    assert ids[oid(o5)] not in (ids[oid(o1)], ids[oid(o4)])
    assert ids[oid(o6)] == ids[oid(o1)]
    assert keys[ids[oid(o1)]] == o1["claim_key"]

    joins = list(joins)
    assert len(joins) == 1
    join = joins[0]
    assert field(join, "observation_id") == oid(o3)
    assert field(join, "rule") == "match"
    assert field(join, "matched") == oid(o1)
    assert field(join, "claim_id") == ids[oid(o1)]

    assert claim_identity.FILE == "claims.jsonl"
    path = ledger_dir / claim_identity.FILE
    text = path.read_text(encoding="utf-8")
    assert text.endswith("\n")
    lines = text.split("\n")[:-1]
    assert len(lines) == 6
    records = [json.loads(line) for line in lines]
    assert [r["observation_id"] for r in records] == [oid(o) for o in observations]
    for line, record in zip(lines, records):
        assert line == json.dumps(record, ensure_ascii=False, sort_keys=True)
        assert record["claim_id"] == ids[record["observation_id"]]

    rec6 = records[5]
    assert rec6["rule"] == "key"
    assert rec6["matched"] == oid(o1)

    assert records[1] == {
        "claim_id": ids[oid(o2)],
        "claim_key": o2["claim_key"],
        "matched": None,
        "observation_id": oid(o2),
        "rule": "new",
    }