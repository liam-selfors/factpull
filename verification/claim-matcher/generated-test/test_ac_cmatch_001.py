# hotdocs-criterion: sha256:7e4b3670e75efd6b69c0004864c54f937c03a4c3b8b86d8d602571786576acbc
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


def _fact_ledger():
    gen = next(p for p in Path(claim_matcher.__file__).resolve().parents if p.name == "gen")
    base = gen / "fact-ledger"
    path = base / "fact_ledger.py"
    if not path.is_file():
        path = base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "fact_ledger")


def _evidence(source, start, end):
    return {
        "source_id": source,
        "location": {"start": start, "end": end},
        "quote": "q",
        "confidence": 0.9,
    }


def _entity(entity_type, name, source, start, end):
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
        "evidence": _evidence(source, start, end),
    }


def _relationship(entity_type, name, relation, target_type, target_name, source, start, end):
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
        "evidence": _evidence(source, start, end),
    }


def _build_ledger(fl):
    run_specs = {
        "r1": ("s", "h", 1),
        "r2": ("s", "h", 2),
        "r3": ("s", "h0", 1),
        "rt": ("t", "h", 1),
    }
    runs = []
    run_ids = {}
    sources = {}
    for i, (label, (source, chash, pass_no)) in enumerate(run_specs.items()):
        digest = "digest-" + label
        rid = fl.run_id(source, chash, "m", "p", pass_no, digest)
        run_ids[label] = rid
        sources[label] = source
        runs.append({
            "run_id": rid,
            "kind": "extract",
            "source_id": source,
            "content_hash": chash,
            "model": "m",
            "prompt_version": "p",
            "pass_no": pass_no,
            "output_digest": digest,
            "started_at": "2026-01-0" + str(i + 1) + "T00:00:00Z",
        })

    def ent(run, t, n, a, b):
        return (run, _entity(t, n, sources[run], a, b))

    specs = [
        ("e1", ent("r1", "open_question", "Alembic for CSV tables", 0, 60)),
        ("e2", ent("r2", "open_question", "Alembic for changing CSV files", 30, 60)),
        ("e3", ent("r3", "open_question", "Alembic for changing CSV files", 500, 540)),
        ("e4", ("r1", _relationship("open_question", "Alembic for CSV tables", "raised_by",
                                    "person", "Ann", "s", 0, 60))),
        ("e5", ent("r1", "risk", "Delay", 0, 60)),
        ("e6", ent("r2", "open_question", "Other question", 50, 80)),
        ("e7", ent("rt", "open_question", "Unrelated topic", 30, 60)),
        ("e8", ent("r1", "open_question", "Second topic", 0, 20)),
        ("e9", ent("r3", "open_question", "Stale topic", 0, 60)),
        ("f1", ent("r1", "decision", "Ship Friday", 100, 120)),
        ("f2", ent("r2", "decision", "Ship on Friday", 100, 118)),
    ]
    observations = []
    labels = []
    for label, (run, fact) in specs:
        rid = run_ids[run]
        observations.append({
            "observation_id": fl.observation_id(rid, fact),
            "run_id": rid,
            "claim_key": fl.claim_key(fact),
            "fact": fact,
            "message_id": None,
        })
        labels.append(label)
    ledger = fl.Ledger(runs=runs, observations=observations, events=[])
    return ledger, runs, observations, labels


def test_canonicalize_entity_aliases_and_same_span(tmp_path):
    fl = _fact_ledger()
    ledger, runs, observations, labels = _build_ledger(fl)
    runs_before = copy.deepcopy(runs)
    obs_before = copy.deepcopy(observations)

    result = claim_matcher.canonicalize(ledger, {"s": "h", "t": "h"}, model=None,
                                        repo_root=str(tmp_path))

    assert list(field(result, "runs")) == runs_before
    assert list(field(result, "events")) == []
    out = list(field(result, "observations"))
    assert len(out) == 11
    assert [field(o, "observation_id") for o in out] == [o["observation_id"] for o in obs_before]
    by = dict(zip(labels, out))

    # every input key is kept
    for label, before in zip(labels, obs_before):
        o = by[label]
        for key in before:
            if key == "claim_key":
                continue
            assert field(o, key) == before[key]
        assert field(o, "raw_claim_key") == before["claim_key"]

    e1 = by["e1"]
    assert field(e1, "raw_claim_key") == "entity|open_question|alembic for csv tables"
    assert field(e1, "claim_key") == "entity|open_question|alembic for changing csv files"
    assert field(e1, "entity_key") == "entity|open_question|alembic for changing csv files"
    assert field(e1, "target_key") is None

    e4 = by["e4"]
    assert field(e4, "claim_key") == (
        "relationship|open_question|alembic for changing csv files|raised_by|person|ann")
    assert field(e4, "entity_key") == "entity|open_question|alembic for changing csv files"
    assert field(e4, "target_key") == "entity|person|ann"

    assert field(by["f2"], "claim_key") == "entity|decision|ship friday"

    for label in ("e2", "e3", "e5", "e6", "e7", "e8", "e9", "f1"):
        o = by[label]
        assert field(o, "claim_key") == field(o, "raw_claim_key"), label

    # inputs untouched
    assert observations == obs_before
    for o in observations:
        assert "raw_claim_key" not in o
    for o in ledger.observations:
        assert "raw_claim_key" not in o


def test_same_span():
    def ev(a, b):
        return {"location": {"start": a, "end": b}}

    assert claim_matcher.same_span(ev(0, 10), ev(5, 20)) is True
    assert claim_matcher.same_span(ev(0, 10), ev(6, 20)) is False
    assert claim_matcher.same_span(ev(0, 10), ev(10, 20)) is False