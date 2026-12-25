# hotdocs-criterion: sha256:cf328a0c6ba63a01e51dd72bd7068abbd26b13cd5d7e89bcd186237b5811be4e
import dataclasses
import hashlib
import importlib.util
import json
import os
import sys
from pathlib import Path

import discrepancy_detector


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


@dataclasses.dataclass(eq=True)
class _LocalLedger:
    runs: list
    observations: list
    events: list


def _gen_dir():
    try:
        here = Path(discrepancy_detector.__file__).resolve()
    except Exception:
        return None
    for p in here.parents:
        if p.name == "gen":
            return p
    return None


def _ledger_class():
    candidates = []
    gen = _gen_dir()
    cwd_base = Path(os.getcwd()) / "gen" / "fact-ledger"
    candidates.append(cwd_base)
    if gen is not None:
        candidates.append(gen / "fact-ledger")
    for base in candidates:
        path = base / "fact_ledger.py"
        if not path.is_file():
            path = base / "fact_ledger" / "__init__.py"
        if not path.is_file():
            continue
        existing = sys.modules.get("fact_ledger")
        if existing is not None and getattr(existing, "__file__", None):
            try:
                if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
                    return existing.Ledger
            except Exception:
                pass
        try:
            return load_module(str(path), "fact_ledger").Ledger
        except Exception:
            continue
    return _LocalLedger


def _hid(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _run_id(source, content_hash):
    return _hid("|".join([source, content_hash, "m", "p", "1", "d"]))


def _obs_id(run_id, fact):
    return _hid(run_id + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


def _evidence(source):
    return {"source_id": source, "location": None, "quote": "q", "confidence": 0.9}


def _entity(entity_type, name, source):
    return {"kind": "entity", "entity_type": entity_type, "entity_name": name, "attribute": None,
            "value": None, "value_type": None, "target_type": None, "target_name": None,
            "relation": None, "evidence": _evidence(source)}


def _attribute(entity_type, name, attribute, value, source):
    return {"kind": "attribute", "entity_type": entity_type, "entity_name": name, "attribute": attribute,
            "value": value, "value_type": "string", "target_type": None, "target_name": None,
            "relation": None, "evidence": _evidence(source)}


def _relationship(entity_type, name, relation, target_type, target_name, source):
    return {"kind": "relationship", "entity_type": entity_type, "entity_name": name, "attribute": None,
            "value": None, "value_type": None, "target_type": target_type, "target_name": target_name,
            "relation": relation, "evidence": _evidence(source)}


A = "entity|action_item|reallocate cmp value to llodra"
B = "attribute|decision|deal allocation|owner"
C = "relationship|decision|deal allocation|decided_by|person|john llodra"
D = "attribute|risk|cmp|amount"
E = "entity|decision|original value"


def _build():
    Ledger = _ledger_class()
    ra = _run_id("a", "ha")
    rb = _run_id("b", "hb")
    runs = [
        {"run_id": ra, "kind": "extract", "source_id": "a", "content_hash": "ha", "model": "m",
         "prompt_version": "p", "pass_no": 1, "output_digest": "d", "started_at": "2026-12-01T00:00:00Z"},
        {"run_id": rb, "kind": "extract", "source_id": "b", "content_hash": "hb", "model": "m",
         "prompt_version": "p", "pass_no": 1, "output_digest": "d", "started_at": "2026-12-01T00:00:00Z"},
    ]
    specs = [
        ("x1", ra, _entity("action_item", "Reallocate CMP value to Llodra", "a"), A, None),
        ("x2", rb, _attribute("decision", "Deal allocation", "owner", "Jeff Ader", "b"), B, None),
        ("x3", rb, _relationship("decision", "Deal allocation", "decided_by", "person", "John Llodra", "b"), C, None),
        ("x5", ra, _attribute("risk", "CMP", "amount", "$5 MM", "a"), D, None),
        ("x4", rb, _attribute("decision", "Original value", "value", "$4 MM", "b"), D, E),
        ("x6", rb, _entity("decision", "Original value", "b"), E, None),
    ]
    observations = []
    ids = {}
    for name, rid, fact, key, entity_key in specs:
        oid = _obs_id(rid, fact)
        ids[name] = oid
        obs = {"observation_id": oid, "run_id": rid, "claim_key": key, "fact": fact, "message_id": None}
        if entity_key is not None:
            obs["entity_key"] = entity_key
        observations.append(obs)
    ledger = Ledger(runs=runs, observations=observations, events=[])
    return ledger, ids


def _detect(ledger, contradictions=None):
    if contradictions is None:
        return discrepancy_detector.detect(
            ledger, {"a": "ha", "b": "hb"}, now="2026-12-10T10:00:00Z")
    return discrepancy_detector.detect(
        ledger, {"a": "ha", "b": "hb"}, now="2026-12-10T10:00:00Z",
        contradictions=contradictions)


LABEL_A = 'action_item "Reallocate CMP value to Llodra"'
LABEL_B = 'decision "Deal allocation": owner = jeff ader'
LABEL_C = 'decision "Deal allocation" decided_by "John Llodra"'


def test_contradiction_filtering_and_fields():
    ledger, ids = _build()
    result = _detect(ledger, [[C, A], [B, A], [A, B], ["entity|x|missing", A], [A, A], [E, D]])
    discs = list(field(result, "discrepancies"))
    pairs = [(field(d, "kind"), field(d, "claim_key")) for d in discs]
    assert pairs == [("value_conflict", D), ("contradiction", A)]

    con = discs[1]
    assert field(con, "discrepancy_id") == discrepancy_detector.discrepancy_id("contradiction", A + "||" + B)
    assert field(con, "discrepancy_id") == _hid("contradiction|" + A + "||" + B)
    assert field(con, "status") == "open"
    assert list(field(con, "values")) == [LABEL_A, LABEL_B]
    assert list(field(con, "observation_ids")) == [ids["x1"], ids["x2"]]
    assert list(field(con, "source_ids")) == ["a", "b"]
    assert field(con, "suggested_check") == (
        "These claims disagree: " + LABEL_A + " / " + LABEL_B + ". Check which one holds now.")


def test_relationship_label_when_only_c_a():
    ledger, ids = _build()
    result = _detect(ledger, [[C, A]])
    cons = [d for d in field(result, "discrepancies") if field(d, "kind") == "contradiction"]
    assert len(cons) == 1
    assert list(field(cons[0], "values")) == [LABEL_A, LABEL_C]


def test_no_contradictions_only_value_conflict():
    ledger, ids = _build()
    result = _detect(ledger)
    pairs = [(field(d, "kind"), field(d, "claim_key")) for d in field(result, "discrepancies")]
    assert pairs == [("value_conflict", D)]