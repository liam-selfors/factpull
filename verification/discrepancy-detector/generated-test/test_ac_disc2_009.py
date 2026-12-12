# hotdocs-criterion: sha256:fe3d27304d587c1d4fde46aa7f61ee4468562ad947fc7dc2caa6554423553d05
import hashlib
import importlib.util
import sys
from pathlib import Path

import discrepancy_detector


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _fact_ledger():
    gen = next(p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen")
    base = gen / "fact-ledger"
    path = base / "fact_ledger.py" if (base / "fact_ledger.py").is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fact_ledger")


A = "entity|action_item|reallocate cmp value to llodra"
B = "attribute|decision|deal allocation|owner"
C = "relationship|decision|deal allocation|decided_by|person|john llodra"
D = "attribute|risk|cmp|amount"
E = "entity|decision|original value"


def _evidence(source):
    return {"source_id": source, "location": None, "quote": "q", "confidence": 0.9}


def _entity(entity_type, name, source):
    return {
        "kind": "entity", "entity_type": entity_type, "entity_name": name,
        "attribute": None, "value": None, "value_type": None,
        "target_type": None, "target_name": None, "relation": None,
        "evidence": _evidence(source),
    }


def _attribute(entity_type, name, attribute, value, source):
    return {
        "kind": "attribute", "entity_type": entity_type, "entity_name": name,
        "attribute": attribute, "value": value, "value_type": "string",
        "target_type": None, "target_name": None, "relation": None,
        "evidence": _evidence(source),
    }


def _relationship(entity_type, name, relation, target_type, target_name, source):
    return {
        "kind": "relationship", "entity_type": entity_type, "entity_name": name,
        "attribute": None, "value": None, "value_type": None,
        "target_type": target_type, "target_name": target_name, "relation": relation,
        "evidence": _evidence(source),
    }


def _build():
    fl = _fact_ledger()
    runs = {}
    run_list = []
    for source, h in (("a", "ha"), ("b", "hb")):
        rid = fl.run_id(source, h, "m", "p", 1, "digest-" + source)
        run = {
            "run_id": rid, "kind": "extract", "source_id": source, "content_hash": h,
            "model": "m", "prompt_version": "p", "pass_no": 1,
            "output_digest": "digest-" + source, "started_at": "2026-12-01T00:00:00Z",
        }
        runs[source] = run
        run_list.append(run)

    def obs(source, fact, claim_key=None, entity_key=None):
        rid = runs[source]["run_id"]
        record = {
            "observation_id": fl.observation_id(rid, fact),
            "run_id": rid,
            "claim_key": claim_key if claim_key is not None else fl.claim_key(fact),
            "fact": fact,
            "message_id": None,
        }
        if entity_key is not None:
            record["entity_key"] = entity_key
        return record

    x1 = obs("a", _entity("action_item", "Reallocate CMP value to Llodra", "a"))
    x2 = obs("b", _attribute("decision", "Deal allocation", "owner", "Jeff Ader", "b"))
    x3 = obs("b", _relationship("decision", "Deal allocation", "decided_by", "person", "John Llodra", "b"))
    x5 = obs("a", _attribute("risk", "CMP", "amount", "$5 MM", "a"))
    x4 = obs("b", _attribute("decision", "Original value", "value", "$4 MM", "b"), claim_key=D, entity_key=E)
    x6 = obs("b", _entity("decision", "Original value", "b"))
    observations = [x1, x2, x3, x5, x4, x6]
    ledger = fl.Ledger(runs=run_list, observations=observations, events=[])
    ids = {"x1": x1["observation_id"], "x2": x2["observation_id"]}
    return ledger, ids


def _detect(ledger, tmp_path, contradictions):
    return discrepancy_detector.detect(
        ledger, {"a": "ha", "b": "hb"}, now="2026-12-10T10:00:00Z",
        contradictions=contradictions, repo_root=str(tmp_path),
    )


def _discrepancies(detection):
    return list(field(detection, "discrepancies"))


def test_ac_disc2_009_contradiction_filtering(tmp_path):
    ledger, ids = _build()
    detection = _detect(
        ledger, tmp_path,
        [[C, A], [B, A], [A, B], ["entity|x|missing", A], [A, A], [E, D]],
    )
    ds = _discrepancies(detection)
    assert [(field(d, "kind"), field(d, "claim_key")) for d in ds] == [
        ("value_conflict", D),
        ("contradiction", A),
    ]
    c = ds[1]
    expected_id = hashlib.sha256(("contradiction|" + A + "||" + B).encode("utf-8")).hexdigest()[:16]
    assert discrepancy_detector.discrepancy_id("contradiction", A + "||" + B) == expected_id
    assert field(c, "discrepancy_id") == expected_id
    assert field(c, "status") == "open"
    assert list(field(c, "values")) == [
        'action_item "Reallocate CMP value to Llodra"',
        'decision "Deal allocation": owner = jeff ader',
    ]
    assert list(field(c, "observation_ids")) == [ids["x1"], ids["x2"]]
    assert list(field(c, "source_ids")) == ["a", "b"]
    assert field(c, "suggested_check") == (
        'These claims disagree: action_item "Reallocate CMP value to Llodra" / '
        'decision "Deal allocation": owner = jeff ader. Check which one holds now.'
    )


def test_ac_disc2_009_relationship_label(tmp_path):
    ledger, _ = _build()
    ds = _discrepancies(_detect(ledger, tmp_path, [[C, A]]))
    contradictions = [d for d in ds if field(d, "kind") == "contradiction"]
    assert len(contradictions) == 1
    assert list(field(contradictions[0], "values")) == [
        'action_item "Reallocate CMP value to Llodra"',
        'decision "Deal allocation" decided_by "John Llodra"',
    ]


def test_ac_disc2_009_no_contradictions(tmp_path):
    ledger, _ = _build()
    ds = _discrepancies(_detect(ledger, tmp_path, []))
    assert [(field(d, "kind"), field(d, "claim_key")) for d in ds] == [("value_conflict", D)]