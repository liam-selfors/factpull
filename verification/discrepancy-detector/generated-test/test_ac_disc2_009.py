# hotdocs-criterion: sha256:7eea15a7f03cff0124cdc74f8e32429e8ef69eb54bb213e6b21d8f176c961fb0
import dataclasses
import hashlib
import importlib.util
import json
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


def _find_gen():
    try:
        here = Path(discrepancy_detector.__file__).resolve()
    except Exception:
        return None
    for p in here.parents:
        if p.name == "gen":
            return p
    return None


def _repo_root():
    cwd = Path(".").resolve()
    if (cwd / "gen" / "fact-ledger").is_dir():
        return str(cwd)
    gen = _find_gen()
    if gen is not None:
        return str(gen.parent)
    return "."


@dataclasses.dataclass(eq=True)
class _LocalLedger:
    runs: list
    observations: list
    events: list


def _ledger_class():
    root = Path(_repo_root())
    candidates = [root / "gen" / "fact-ledger"]
    gen = _find_gen()
    if gen is not None:
        candidates.append(gen / "fact-ledger")
    for base in candidates:
        for path in (base / "fact_ledger.py", base / "fact_ledger" / "__init__.py"):
            if path.is_file():
                existing = sys.modules.get("fact_ledger")
                try:
                    if existing is not None and getattr(existing, "__file__", None) and \
                            Path(existing.__file__).resolve() == path.resolve():
                        return existing.Ledger
                    return load_module(str(path), "fact_ledger").Ledger
                except Exception:
                    return _LocalLedger
    return _LocalLedger


def _h16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _normalize(t):
    if t is None:
        return ""
    return " ".join(str(t).casefold().split())


def _claim_key(fact):
    k = fact["kind"]
    if k == "entity":
        parts = ["entity", fact["entity_type"], _normalize(fact["entity_name"])]
    elif k == "attribute":
        parts = ["attribute", fact["entity_type"], _normalize(fact["entity_name"]),
                 _normalize(fact["attribute"])]
    else:
        parts = ["relationship", fact["entity_type"], _normalize(fact["entity_name"]),
                 _normalize(fact["relation"]), fact["target_type"], _normalize(fact["target_name"])]
    return "|".join(parts)


A = "entity|action_item|reallocate cmp value to llodra"
B = "attribute|decision|deal allocation|owner"
C = "relationship|decision|deal allocation|decided_by|person|john llodra"
D = "attribute|risk|cmp|amount"
E = "entity|decision|original value"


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


def _run(source_id, content_hash):
    digest = "digest-" + source_id
    rid = _h16("|".join([source_id, content_hash, "m", "p", "1", digest]))
    return {
        "run_id": rid, "kind": "extract", "source_id": source_id,
        "content_hash": content_hash, "model": "m", "prompt_version": "p",
        "pass_no": 1, "output_digest": digest,
        "started_at": "2026-12-01T00:00:00Z",
    }


def _obs(run, fact, claim_key=None, entity_key=None):
    oid = _h16(run["run_id"] + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"),
                                                ensure_ascii=False))
    obs = {
        "observation_id": oid,
        "run_id": run["run_id"],
        "claim_key": claim_key if claim_key is not None else _claim_key(fact),
        "fact": fact,
        "message_id": None,
    }
    if entity_key is not None:
        obs["entity_key"] = entity_key
    return obs


def _build():
    ra = _run("a", "ha")
    rb = _run("b", "hb")
    x1 = _obs(ra, _entity("action_item", "Reallocate CMP value to Llodra", "a"))
    x2 = _obs(rb, _attribute("decision", "Deal allocation", "owner", "Jeff Ader", "b"))
    x3 = _obs(rb, _relationship("decision", "Deal allocation", "decided_by", "person", "John Llodra", "b"))
    x5 = _obs(ra, _attribute("risk", "CMP", "amount", "$5 MM", "a"))
    x4 = _obs(rb, _attribute("decision", "Original value", "value", "$4 MM", "b"),
              claim_key="attribute|risk|cmp|amount", entity_key="entity|decision|original value")
    x6 = _obs(rb, _entity("decision", "Original value", "b"))
    observations = [x1, x2, x3, x5, x4, x6]
    Ledger = _ledger_class()
    ledger = Ledger(runs=[ra, rb], observations=observations, events=[])
    ids = {"x1": x1["observation_id"], "x2": x2["observation_id"], "x3": x3["observation_id"],
           "x4": x4["observation_id"], "x5": x5["observation_id"], "x6": x6["observation_id"]}
    return ledger, ids


def _detect(contradictions):
    ledger, ids = _build()
    result = discrepancy_detector.detect(
        ledger, {"a": "ha", "b": "hb"}, now="2026-12-10T10:00:00Z",
        contradictions=contradictions, repo_root=_repo_root(),
    )
    return result, ids


def _did(kind, key):
    return _h16(kind + "|" + key)


def test_contradiction_filtering_and_fields():
    result, ids = _detect([[C, A], [B, A], [A, B], ["entity|x|missing", A], [A, A], [E, D]])
    discs = list(field(result, "discrepancies"))
    kinds = [(field(d, "kind"), field(d, "claim_key")) for d in discs]
    assert kinds == [("value_conflict", D), ("contradiction", A)]

    contra = discs[1]
    assert field(contra, "discrepancy_id") == _did("contradiction", A + "||" + B)
    assert field(contra, "discrepancy_id") == discrepancy_detector.discrepancy_id("contradiction", A + "||" + B)
    assert field(contra, "status") == "open"
    assert list(field(contra, "values")) == [
        'action_item "Reallocate CMP value to Llodra"',
        'decision "Deal allocation": owner = jeff ader',
    ]
    assert list(field(contra, "observation_ids")) == [ids["x1"], ids["x2"]]
    assert list(field(contra, "source_ids")) == ["a", "b"]
    assert field(contra, "suggested_check") == (
        'These claims disagree: action_item "Reallocate CMP value to Llodra" / '
        'decision "Deal allocation": owner = jeff ader. Check which one holds now.'
    )


def test_relationship_label_in_contradiction():
    result, _ = _detect([[C, A]])
    contras = [d for d in field(result, "discrepancies") if field(d, "kind") == "contradiction"]
    assert len(contras) == 1
    assert list(field(contras[0], "values")) == [
        'action_item "Reallocate CMP value to Llodra"',
        'decision "Deal allocation" decided_by "John Llodra"',
    ]


def test_no_contradictions_only_value_conflict():
    result, _ = _detect([])
    discs = field(result, "discrepancies")
    assert [(field(d, "kind"), field(d, "claim_key")) for d in discs] == [("value_conflict", D)]