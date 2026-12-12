# hotdocs-criterion: sha256:7cb1c146e2bf39fd8eada5d1ebae7db7f00bafa04a011439a4b12dd3282c2b4e
import copy
import importlib.util
import sys
from pathlib import Path

import claim_matcher


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _gen_dir():
    return next(p for p in Path(claim_matcher.__file__).resolve().parents if p.name == "gen")


def _load_fact_ledger():
    gen = _gen_dir()
    base = gen / "fact-ledger"
    flat = base / "fact_ledger.py"
    path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
    resolved = str(path.resolve())
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        if str(Path(existing.__file__).resolve()) == resolved:
            return existing
    return load_module(str(path), "fact_ledger")


def _run(run_id, source_id, content_hash, pass_no):
    return {
        "run_id": run_id,
        "kind": "extract",
        "source_id": source_id,
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": pass_no,
        "output_digest": "d-" + run_id,
        "started_at": "2026-01-01T00:00:00Z",
    }


def _evidence(source_id, start, end):
    return {
        "source_id": source_id,
        "location": {"start": start, "end": end},
        "quote": "q",
        "confidence": 0.9,
    }


def _entity_fact(entity_type, name, source_id, start, end):
    return {
        "kind": "entity",
        "entity_type": entity_type,
        "entity_name": name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": _evidence(source_id, start, end),
    }


def _rel_fact(entity_type, name, relation, target_type, target_name, source_id, start, end):
    return {
        "kind": "relationship",
        "entity_type": entity_type,
        "entity_name": name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": target_type,
        "target_name": target_name,
        "relation": relation,
        "evidence": _evidence(source_id, start, end),
    }


def test_canonicalize_entity_aliases_and_same_span():
    fl = _load_fact_ledger()
    repo_root = str(_gen_dir().parent)

    runs = [
        _run("r1", "s", "h", 1),
        _run("r2", "s", "h", 2),
        _run("r3", "s", "h0", 1),
        _run("rt", "t", "h", 1),
    ]
    run_source = {r["run_id"]: r["source_id"] for r in runs}

    specs = [
        ("e1", "r1", ("entity", "open_question", "Alembic for CSV tables", 0, 60)),
        ("e2", "r2", ("entity", "open_question", "Alembic for changing CSV files", 30, 60)),
        ("e3", "r3", ("entity", "open_question", "Alembic for changing CSV files", 500, 540)),
        ("e4", "r1", ("relationship", "open_question", "Alembic for CSV tables", "raised_by", "person", "Ann", 0, 60)),
        ("e5", "r1", ("entity", "risk", "Delay", 0, 60)),
        ("e6", "r2", ("entity", "open_question", "Other question", 50, 80)),
        ("e7", "rt", ("entity", "open_question", "Unrelated topic", 30, 60)),
        ("e8", "r1", ("entity", "open_question", "Second topic", 0, 20)),
        ("e9", "r3", ("entity", "open_question", "Stale topic", 0, 60)),
        ("f1", "r1", ("entity", "decision", "Ship Friday", 100, 120)),
        ("f2", "r2", ("entity", "decision", "Ship on Friday", 100, 118)),
    ]

    observations = []
    for oid, rid, spec in specs:
        src = run_source[rid]
        if spec[0] == "entity":
            _, et, name, a, b = spec
            fact = _entity_fact(et, name, src, a, b)
        else:
            _, et, name, rel, tt, tn, a, b = spec
            fact = _rel_fact(et, name, rel, tt, tn, src, a, b)
        observations.append({
            "observation_id": oid,
            "run_id": rid,
            "claim_key": fl.claim_key(fact),
            "fact": fact,
            "message_id": None,
        })

    ledger = fl.Ledger(runs=runs, observations=observations, events=[])
    before = copy.deepcopy(observations)
    runs_before = copy.deepcopy(runs)

    result = claim_matcher.canonicalize(ledger, {"s": "h", "t": "h"}, model=None, repo_root=repo_root)

    assert field(result, "runs") == runs_before
    assert field(result, "events") == []
    out = field(result, "observations")
    assert len(out) == 11
    assert [field(o, "observation_id") for o in out] == [o["observation_id"] for o in before]

    by_id = {field(o, "observation_id"): o for o in out}

    # every key of the input observation is carried over
    for orig in before:
        res = by_id[orig["observation_id"]]
        for k, v in orig.items():
            if k == "claim_key":
                continue
            assert field(res, k) == v
        assert field(res, "raw_claim_key") == orig["claim_key"]

    e1 = by_id["e1"]
    assert field(e1, "raw_claim_key") == "entity|open_question|alembic for csv tables"
    assert field(e1, "claim_key") == "entity|open_question|alembic for changing csv files"
    assert field(e1, "entity_key") == "entity|open_question|alembic for changing csv files"
    assert field(e1, "target_key") is None

    e4 = by_id["e4"]
    assert field(e4, "claim_key") == (
        "relationship|open_question|alembic for changing csv files|raised_by|person|ann"
    )
    assert field(e4, "entity_key") == "entity|open_question|alembic for changing csv files"
    assert field(e4, "target_key") == "entity|person|ann"

    assert field(by_id["f2"], "claim_key") == "entity|decision|ship friday"

    for oid in ("e2", "e3", "e5", "e6", "e7", "e8", "e9", "f1"):
        o = by_id[oid]
        assert field(o, "claim_key") == field(o, "raw_claim_key"), oid

    # input dicts unchanged
    for o in observations:
        assert "raw_claim_key" not in o
    assert observations == before
    assert runs == runs_before


def test_same_span():
    def ev(a, b):
        return {"location": {"start": a, "end": b}}

    assert claim_matcher.same_span(ev(0, 10), ev(5, 20)) is True
    assert claim_matcher.same_span(ev(0, 10), ev(6, 20)) is False
    assert claim_matcher.same_span(ev(0, 10), ev(10, 20)) is False