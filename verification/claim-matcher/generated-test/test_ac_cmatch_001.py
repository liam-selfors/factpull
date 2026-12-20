# hotdocs-criterion: sha256:d06822b3608f77c422d786f7e46e19d676d743d337a9be8f62ccad9ddbe96f52
import copy
import dataclasses
import hashlib
import importlib.util
import json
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


@dataclasses.dataclass(eq=True)
class _LocalLedger:
    runs: list
    observations: list
    events: list


def _ledger_class():
    try:
        here = Path(claim_matcher.__file__).resolve()
    except Exception:
        return _LocalLedger
    gen = None
    for p in here.parents:
        if p.name == "gen":
            gen = p
            break
    if gen is None:
        return _LocalLedger
    base = gen / "fact-ledger"
    path = base / "fact_ledger.py"
    if not path.is_file():
        path = base / "fact_ledger" / "__init__.py"
    if not path.is_file():
        return _LocalLedger
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve() and hasattr(existing, "Ledger"):
                return existing.Ledger
        except OSError:
            pass
    try:
        module = load_module(str(path), "fact_ledger")
        return module.Ledger
    except Exception:
        return _LocalLedger


def _normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def _claim_key(fact):
    kind = fact["kind"]
    if kind == "entity":
        parts = ["entity", fact["entity_type"], _normalize(fact["entity_name"])]
    elif kind == "attribute":
        parts = ["attribute", fact["entity_type"], _normalize(fact["entity_name"]),
                 _normalize(fact["attribute"])]
    else:
        parts = ["relationship", fact["entity_type"], _normalize(fact["entity_name"]),
                 _normalize(fact["relation"]), fact["target_type"],
                 _normalize(fact["target_name"])]
    return "|".join(parts)


def _run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    text = "|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest])
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _observation_id(run_id, fact):
    text = run_id + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _fact(kind, entity_type, entity_name, source, start, end,
          relation=None, target_type=None, target_name=None):
    return {
        "kind": kind,
        "entity_type": entity_type,
        "entity_name": entity_name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": target_type,
        "target_name": target_name,
        "relation": relation,
        "evidence": {
            "source_id": source,
            "location": {"start": start, "end": end},
            "quote": "q",
            "confidence": 0.9,
        },
    }


def _build():
    run_specs = {
        "r1": ("s", "h", 1),
        "r2": ("s", "h", 2),
        "r3": ("s", "h0", 1),
        "rt": ("t", "h", 1),
    }
    runs = []
    run_ids = {}
    for name, (source, chash, pass_no) in run_specs.items():
        rid = _run_id(source, chash, "m", "p", pass_no, "digest-" + name)
        run_ids[name] = rid
        runs.append({
            "run_id": rid,
            "kind": "extract",
            "source_id": source,
            "content_hash": chash,
            "model": "m",
            "prompt_version": "p",
            "pass_no": pass_no,
            "output_digest": "digest-" + name,
            "started_at": "2026-01-01T00:00:00Z",
        })

    specs = [
        ("e1", "r1", dict(kind="entity", entity_type="open_question",
                          entity_name="Alembic for CSV tables", start=0, end=60)),
        ("e2", "r2", dict(kind="entity", entity_type="open_question",
                          entity_name="Alembic for changing CSV files", start=30, end=60)),
        ("e3", "r3", dict(kind="entity", entity_type="open_question",
                          entity_name="Alembic for changing CSV files", start=500, end=540)),
        ("e4", "r1", dict(kind="relationship", entity_type="open_question",
                          entity_name="Alembic for CSV tables", start=0, end=60,
                          relation="raised_by", target_type="person", target_name="Ann")),
        ("e5", "r1", dict(kind="entity", entity_type="risk",
                          entity_name="Delay", start=0, end=60)),
        ("e6", "r2", dict(kind="entity", entity_type="open_question",
                          entity_name="Other question", start=50, end=80)),
        ("e7", "rt", dict(kind="entity", entity_type="open_question",
                          entity_name="Unrelated topic", start=30, end=60)),
        ("e8", "r1", dict(kind="entity", entity_type="open_question",
                          entity_name="Second topic", start=0, end=20)),
        ("e9", "r3", dict(kind="entity", entity_type="open_question",
                          entity_name="Stale topic", start=0, end=60)),
        ("f1", "r1", dict(kind="entity", entity_type="decision",
                          entity_name="Ship Friday", start=100, end=120)),
        ("f2", "r2", dict(kind="entity", entity_type="decision",
                          entity_name="Ship on Friday", start=100, end=118)),
    ]
    observations = []
    names = []
    for name, run, kw in specs:
        source = run_specs[run][0]
        fact = _fact(kw["kind"], kw["entity_type"], kw["entity_name"], source,
                     kw["start"], kw["end"], relation=kw.get("relation"),
                     target_type=kw.get("target_type"), target_name=kw.get("target_name"))
        rid = run_ids[run]
        observations.append({
            "observation_id": _observation_id(rid, fact),
            "run_id": rid,
            "claim_key": _claim_key(fact),
            "fact": fact,
            "message_id": None,
        })
        names.append(name)
    return runs, observations, names


def test_canonicalize_result_keys_and_entity_aliases(tmp_path):
    runs, observations, names = _build()
    events = []
    Ledger = _ledger_class()
    ledger = Ledger(runs=runs, observations=observations, events=events)
    runs_before = copy.deepcopy(runs)
    obs_before = copy.deepcopy(observations)

    result = claim_matcher.canonicalize(ledger, {"s": "h", "t": "h"}, model=None,
                                        repo_root=str(tmp_path))

    assert list(field(result, "runs")) == runs_before
    assert list(field(result, "events")) == []
    out = list(field(result, "observations"))
    assert len(out) == 11
    for before, after in zip(obs_before, out):
        for key, value in before.items():
            if key == "claim_key":
                continue
            assert after[key] == value
        assert after["raw_claim_key"] == before["claim_key"]

    by_name = dict(zip(names, out))

    e1 = by_name["e1"]
    assert e1["raw_claim_key"] == "entity|open_question|alembic for csv tables"
    assert e1["claim_key"] == "entity|open_question|alembic for changing csv files"
    assert e1["entity_key"] == "entity|open_question|alembic for changing csv files"
    assert e1["target_key"] is None

    e4 = by_name["e4"]
    assert e4["claim_key"] == (
        "relationship|open_question|alembic for changing csv files|raised_by|person|ann")
    assert e4["entity_key"] == "entity|open_question|alembic for changing csv files"
    assert e4["target_key"] == "entity|person|ann"

    assert by_name["f2"]["claim_key"] == "entity|decision|ship friday"

    for name in ("e2", "e3", "e5", "e6", "e7", "e8", "e9", "f1"):
        assert by_name[name]["claim_key"] == by_name[name]["raw_claim_key"], name

    for obs in observations:
        assert "raw_claim_key" not in obs
    assert observations == obs_before


def test_same_span():
    def ev(start, end):
        return {"location": {"start": start, "end": end}}

    assert bool(claim_matcher.same_span(ev(0, 10), ev(5, 20))) is True
    assert bool(claim_matcher.same_span(ev(0, 10), ev(6, 20))) is False
    assert bool(claim_matcher.same_span(ev(0, 10), ev(10, 20))) is False