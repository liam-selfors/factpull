# hotdocs-criterion: sha256:79a541ca424a0b4e9a50922531b68092f1fd44abc834029932c9e149bafc0026
import dataclasses
import hashlib
import importlib.util
import json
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


def _ledger_class():
    try:
        gen = None
        for p in Path(discrepancy_detector.__file__).resolve().parents:
            if p.name == "gen":
                gen = p
                break
        if gen is None:
            return _LocalLedger
        base = gen / "fact-ledger"
        flat = base / "fact_ledger.py"
        path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
        if not path.is_file():
            return _LocalLedger
        existing = sys.modules.get("fact_ledger")
        if existing is not None and getattr(existing, "__file__", None):
            if Path(existing.__file__).resolve() == path.resolve():
                return existing.Ledger
        return load_module(str(path), "fact_ledger").Ledger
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
                 _normalize(fact["relation"]), fact["target_type"], _normalize(fact["target_name"])]
    return "|".join(parts)


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    return _sha16("|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest]))


def _obs_id(run_id, fact):
    return _sha16(run_id + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


def _evidence(source_id):
    return {"source_id": source_id, "location": None, "quote": "q", "confidence": 0.9}


def _entity(entity_type, name, source_id):
    return {
        "kind": "entity", "entity_type": entity_type, "entity_name": name,
        "attribute": None, "value": None, "value_type": None,
        "target_type": None, "target_name": None, "relation": None,
        "evidence": _evidence(source_id),
    }


def _attribute(entity_type, name, attribute, value, source_id):
    return {
        "kind": "attribute", "entity_type": entity_type, "entity_name": name,
        "attribute": attribute, "value": value, "value_type": "string",
        "target_type": None, "target_name": None, "relation": None,
        "evidence": _evidence(source_id),
    }


def _relationship(entity_type, name, relation, target_type, target_name, source_id):
    return {
        "kind": "relationship", "entity_type": entity_type, "entity_name": name,
        "attribute": None, "value": None, "value_type": None,
        "target_type": target_type, "target_name": target_name, "relation": relation,
        "evidence": _evidence(source_id),
    }


A = "entity|action_item|reallocate cmp value to llodra"
B = "attribute|decision|deal allocation|owner"
C = "relationship|decision|deal allocation|decided_by|person|john llodra"
D = "attribute|risk|cmp|amount"
E = "entity|decision|original value"


def _build():
    ra = {
        "run_id": _run_id("a", "ha", "m", "p", 1, "da"), "kind": "extract",
        "source_id": "a", "content_hash": "ha", "model": "m", "prompt_version": "p",
        "pass_no": 1, "output_digest": "da", "started_at": "2026-12-01T09:00:00Z",
    }
    rb = {
        "run_id": _run_id("b", "hb", "m", "p", 1, "db"), "kind": "extract",
        "source_id": "b", "content_hash": "hb", "model": "m", "prompt_version": "p",
        "pass_no": 1, "output_digest": "db", "started_at": "2026-12-01T09:00:00Z",
    }

    def obs(run, fact, claim_key=None, entity_key=None):
        o = {
            "observation_id": _obs_id(run["run_id"], fact),
            "run_id": run["run_id"],
            "claim_key": claim_key if claim_key is not None else _claim_key(fact),
            "fact": fact,
            "message_id": None,
        }
        if entity_key is not None:
            o["entity_key"] = entity_key
        return o

    x1 = obs(ra, _entity("action_item", "Reallocate CMP value to Llodra", "a"))
    x2 = obs(rb, _attribute("decision", "Deal allocation", "owner", "Jeff Ader", "b"))
    x3 = obs(rb, _relationship("decision", "Deal allocation", "decided_by", "person", "John Llodra", "b"))
    x5 = obs(ra, _attribute("risk", "CMP", "amount", "$5 MM", "a"))
    x4 = obs(rb, _attribute("decision", "Original value", "value", "$4 MM", "b"),
             claim_key=D, entity_key=E)
    x6 = obs(rb, _entity("decision", "Original value", "b"))

    assert x1["claim_key"] == A
    assert x2["claim_key"] == B
    assert x3["claim_key"] == C
    assert x5["claim_key"] == D
    assert x6["claim_key"] == E

    Ledger = _ledger_class()
    ledger = Ledger(runs=[ra, rb], observations=[x1, x2, x3, x5, x4, x6], events=[])
    return ledger, {"x1": x1, "x2": x2}


def _detect(ledger, repo_root, **kwargs):
    return discrepancy_detector.detect(
        ledger, {"a": "ha", "b": "hb"}, now="2026-12-10T10:00:00Z", repo_root=str(repo_root), **kwargs
    )


def test_ac_disc2_009_contradiction_filtering_and_fields(tmp_path):
    ledger, xs = _build()
    detection = _detect(
        ledger, tmp_path,
        contradictions=[[C, A], [B, A], [A, B], ["entity|x|missing", A], [A, A], [E, D]],
    )
    discs = list(field(detection, "discrepancies"))
    pairs = [(field(d, "kind"), field(d, "claim_key")) for d in discs]
    assert pairs == [("value_conflict", D), ("contradiction", A)]

    con = discs[1]
    assert field(con, "discrepancy_id") == discrepancy_detector.discrepancy_id("contradiction", A + "||" + B)
    assert field(con, "discrepancy_id") == _sha16("contradiction|" + A + "||" + B)
    assert field(con, "status") == "open"
    assert list(field(con, "values")) == [
        'action_item "Reallocate CMP value to Llodra"',
        'decision "Deal allocation": owner = jeff ader',
    ]
    assert list(field(con, "observation_ids")) == [xs["x1"]["observation_id"], xs["x2"]["observation_id"]]
    assert list(field(con, "source_ids")) == ["a", "b"]
    assert field(con, "suggested_check") == (
        'These claims disagree: action_item "Reallocate CMP value to Llodra" / '
        'decision "Deal allocation": owner = jeff ader. Check which one holds now.'
    )


def test_ac_disc2_009_relationship_label(tmp_path):
    ledger, _ = _build()
    detection = _detect(ledger, tmp_path, contradictions=[[C, A]])
    discs = [d for d in field(detection, "discrepancies") if field(d, "kind") == "contradiction"]
    assert len(discs) == 1
    assert list(field(discs[0], "values")) == [
        'action_item "Reallocate CMP value to Llodra"',
        'decision "Deal allocation" decided_by "John Llodra"',
    ]


def test_ac_disc2_009_no_contradictions(tmp_path):
    ledger, _ = _build()
    detection = _detect(ledger, tmp_path)
    pairs = [(field(d, "kind"), field(d, "claim_key")) for d in field(detection, "discrepancies")]
    assert pairs == [("value_conflict", D)]