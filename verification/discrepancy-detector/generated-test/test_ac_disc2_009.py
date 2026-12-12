# hotdocs-criterion: sha256:680e7f625a1bb61189e58231db0a3e0a1e249f5558b3ab971fbe2f7f67fc974a
import hashlib
import importlib.util
import json
import os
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


def _tool_root():
    gen = next(
        p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen"
    )
    return gen.parent


def _load_fact_ledger(repo_root):
    base = Path(repo_root) / "gen" / "fact-ledger"
    flat = base / "fact_ledger.py"
    path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "fact_ledger")


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _evidence(source_id):
    return {"source_id": source_id, "location": None, "quote": "q", "confidence": 0.9}


def _entity_fact(entity_type, entity_name, source_id):
    return {
        "kind": "entity",
        "entity_type": entity_type,
        "entity_name": entity_name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": _evidence(source_id),
    }


def _attribute_fact(entity_type, entity_name, attribute, value, source_id):
    return {
        "kind": "attribute",
        "entity_type": entity_type,
        "entity_name": entity_name,
        "attribute": attribute,
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": _evidence(source_id),
    }


def _relationship_fact(entity_type, entity_name, relation, target_type, target_name, source_id):
    return {
        "kind": "relationship",
        "entity_type": entity_type,
        "entity_name": entity_name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": target_type,
        "target_name": target_name,
        "relation": relation,
        "evidence": _evidence(source_id),
    }


def test_ac_disc2_009_contradictions_dedup_order_and_skip(tmp_path):
    repo_root = str(_tool_root())
    fact_ledger = _load_fact_ledger(repo_root)

    runs = [
        {
            "run_id": "ra",
            "kind": "extract",
            "source_id": "a",
            "content_hash": "ha",
            "model": "m",
            "prompt_version": "p",
            "pass_no": 1,
            "output_digest": "da",
            "started_at": "2026-12-01T10:00:00Z",
        },
        {
            "run_id": "rb",
            "kind": "extract",
            "source_id": "b",
            "content_hash": "hb",
            "model": "m",
            "prompt_version": "p",
            "pass_no": 1,
            "output_digest": "db",
            "started_at": "2026-12-01T11:00:00Z",
        },
    ]

    f1 = _entity_fact("action_item", "Reallocate CMP value to Llodra", "a")
    f2 = _attribute_fact("decision", "Deal allocation", "owner", "Jeff Ader", "b")
    f3 = _relationship_fact("decision", "Deal allocation", "decided_by", "person", "John Llodra", "b")

    x1 = {
        "observation_id": fact_ledger.observation_id("ra", f1),
        "run_id": "ra",
        "claim_key": fact_ledger.claim_key(f1),
        "fact": f1,
        "message_id": None,
    }
    x2 = {
        "observation_id": fact_ledger.observation_id("rb", f2),
        "run_id": "rb",
        "claim_key": fact_ledger.claim_key(f2),
        "fact": f2,
        "message_id": None,
    }
    x3 = {
        "observation_id": fact_ledger.observation_id("rb", f3),
        "run_id": "rb",
        "claim_key": fact_ledger.claim_key(f3),
        "fact": f3,
        "message_id": None,
    }

    A = "entity|action_item|reallocate cmp value to llodra"
    B = "attribute|decision|deal allocation|owner"
    C = "relationship|decision|deal allocation|decided_by|person|john llodra"
    assert x1["claim_key"] == A
    assert x2["claim_key"] == B
    assert x3["claim_key"] == C

    ledger = fact_ledger.Ledger(runs=runs, observations=[x1, x2, x3], events=[])
    current = {"a": "ha", "b": "hb"}
    now = "2026-12-10T10:00:00Z"

    detection = discrepancy_detector.detect(
        ledger,
        current,
        now=now,
        contradictions=[[B, A], [A, B], ["entity|x|missing", A], [A, A], [C, A]],
        repo_root=repo_root,
    )

    discrepancies = list(field(detection, "discrepancies"))
    assert len(discrepancies) == 2
    for d in discrepancies:
        assert field(d, "kind") == "contradiction"
        assert field(d, "status") == "open"
        assert field(d, "claim_key") == A

    id_ab = discrepancy_detector.discrepancy_id("contradiction", A + "||" + B)
    id_ac = discrepancy_detector.discrepancy_id("contradiction", A + "||" + C)
    assert id_ab == _sha16("contradiction|" + A + "||" + B)
    assert id_ac == _sha16("contradiction|" + A + "||" + C)

    first, second = discrepancies
    assert field(first, "discrepancy_id") == id_ab
    assert list(field(first, "values")) == [
        'action_item "Reallocate CMP value to Llodra"',
        'decision "Deal allocation": owner = jeff ader',
    ]
    assert list(field(first, "observation_ids")) == [x1["observation_id"], x2["observation_id"]]
    assert list(field(first, "source_ids")) == ["a", "b"]
    assert field(first, "suggested_check") == (
        'These claims disagree: action_item "Reallocate CMP value to Llodra" / '
        'decision "Deal allocation": owner = jeff ader. Check which one holds now.'
    )

    assert field(second, "discrepancy_id") == id_ac
    assert list(field(second, "values")) == [
        'action_item "Reallocate CMP value to Llodra"',
        'decision "Deal allocation" decided_by "John Llodra"',
    ]

    new_events = list(field(detection, "new_events"))
    assert len(new_events) == 2
    for e in new_events:
        assert field(e, "action") == "opened"
    assert sorted(field(e, "discrepancy_id") for e in new_events) == sorted([id_ab, id_ac])

    detection2 = discrepancy_detector.detect(
        ledger,
        current,
        now=now,
        repo_root=repo_root,
    )
    assert list(field(detection2, "discrepancies")) == []