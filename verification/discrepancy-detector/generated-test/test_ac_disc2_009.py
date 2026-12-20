# hotdocs-criterion: sha256:9a1827ef16127438da6d264abc7c5c9133a6ce0bd7496d49a4074ac51b8e3b45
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


def _gen_dir():
    try:
        for p in Path(discrepancy_detector.__file__).resolve().parents:
            if p.name == "gen":
                return p
    except Exception:
        pass
    return None


def _detect_kwargs():
    gen = _gen_dir()
    if gen is not None and (gen / "fact-ledger").is_dir():
        return {"repo_root": str(gen.parent)}
    return {}


@dataclasses.dataclass(eq=True)
class _LocalLedger:
    runs: list
    observations: list
    events: list


def _ledger_class():
    gen = _gen_dir()
    if gen is None:
        return _LocalLedger
    base = gen / "fact-ledger"
    flat = base / "fact_ledger.py"
    pkg = base / "fact_ledger" / "__init__.py"
    path = flat if flat.is_file() else (pkg if pkg.is_file() else None)
    if path is None:
        return _LocalLedger
    try:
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


def _run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    raw = "|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest])
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _observation_id(run_id, fact):
    raw = run_id + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


A = "entity|action_item|reallocate cmp value to llodra"
B = "attribute|decision|deal allocation|owner"
C = "relationship|decision|deal allocation|decided_by|person|john llodra"
D = "attribute|risk|cmp|amount"
E = "entity|decision|original value"

NOW = "2026-12-10T10:00:00Z"
LABEL_A = 'action_item "Reallocate CMP value to Llodra"'
LABEL_B = 'decision "Deal allocation": owner = jeff ader'
LABEL_C = 'decision "Deal allocation" decided_by "John Llodra"'


def _evidence(source):
    return {"source_id": source, "location": None, "quote": "q", "confidence": 0.9}


def _entity(source, etype, name):
    return {
        "kind": "entity", "entity_type": etype, "entity_name": name,
        "attribute": None, "value": None, "value_type": None,
        "target_type": None, "target_name": None, "relation": None,
        "evidence": _evidence(source),
    }


def _attribute(source, etype, name, attr, value):
    return {
        "kind": "attribute", "entity_type": etype, "entity_name": name,
        "attribute": attr, "value": value, "value_type": "string",
        "target_type": None, "target_name": None, "relation": None,
        "evidence": _evidence(source),
    }


def _relationship(source, etype, name, relation, ttype, tname):
    return {
        "kind": "relationship", "entity_type": etype, "entity_name": name,
        "attribute": None, "value": None, "value_type": None,
        "target_type": ttype, "target_name": tname, "relation": relation,
        "evidence": _evidence(source),
    }


def _build():
    ra_id = _run_id("a", "ha", "m", "p", 1, "digest-a")
    rb_id = _run_id("b", "hb", "m", "p", 1, "digest-b")
    runs = [
        {"run_id": ra_id, "kind": "extract", "source_id": "a", "content_hash": "ha",
         "model": "m", "prompt_version": "p", "pass_no": 1, "output_digest": "digest-a",
         "started_at": "2026-12-01T09:00:00Z"},
        {"run_id": rb_id, "kind": "extract", "source_id": "b", "content_hash": "hb",
         "model": "m", "prompt_version": "p", "pass_no": 1, "output_digest": "digest-b",
         "started_at": "2026-12-01T09:05:00Z"},
    ]

    def obs(run, fact, claim_key=None, entity_key=None):
        rec = {
            "observation_id": _observation_id(run, fact),
            "run_id": run,
            "claim_key": claim_key if claim_key is not None else _claim_key(fact),
            "fact": fact,
            "message_id": None,
        }
        if entity_key is not None:
            rec["entity_key"] = entity_key
        return rec

    x1 = obs(ra_id, _entity("a", "action_item", "Reallocate CMP value to Llodra"))
    x2 = obs(rb_id, _attribute("b", "decision", "Deal allocation", "owner", "Jeff Ader"))
    x3 = obs(rb_id, _relationship("b", "decision", "Deal allocation", "decided_by", "person", "John Llodra"))
    x5 = obs(ra_id, _attribute("a", "risk", "CMP", "amount", "$5 MM"))
    x4 = obs(rb_id, _attribute("b", "decision", "Original value", "value", "$4 MM"),
             claim_key=D, entity_key=E)
    x6 = obs(rb_id, _entity("b", "decision", "Original value"))
    observations = [x1, x2, x3, x5, x4, x6]
    ledger_cls = _ledger_class()
    ledger = ledger_cls(runs=runs, observations=observations, events=[])
    ids = {
        "x1": x1["observation_id"], "x2": x2["observation_id"], "x3": x3["observation_id"],
        "x4": x4["observation_id"], "x5": x5["observation_id"], "x6": x6["observation_id"],
    }
    return ledger, ids


def _kinds_keys(detection):
    return [(field(d, "kind"), field(d, "claim_key")) for d in field(detection, "discrepancies")]


def test_contradiction_filtering_and_fields():
    assert _claim_key(_entity("a", "action_item", "Reallocate CMP value to Llodra")) == A
    assert _claim_key(_attribute("b", "decision", "Deal allocation", "owner", "Jeff Ader")) == B
    assert _claim_key(_relationship("b", "decision", "Deal allocation", "decided_by", "person", "John Llodra")) == C
    assert _claim_key(_attribute("a", "risk", "CMP", "amount", "$5 MM")) == D
    assert _claim_key(_entity("b", "decision", "Original value")) == E

    ledger, ids = _build()
    detection = discrepancy_detector.detect(
        ledger, {"a": "ha", "b": "hb"}, now=NOW,
        contradictions=[[C, A], [B, A], [A, B], ["entity|x|missing", A], [A, A], [E, D]],
        **_detect_kwargs()
    )
    assert _kinds_keys(detection) == [("value_conflict", D), ("contradiction", A)]

    contra = field(detection, "discrepancies")[1]
    assert field(contra, "discrepancy_id") == discrepancy_detector.discrepancy_id("contradiction", A + "||" + B)
    expected_id = hashlib.sha256(("contradiction|" + A + "||" + B).encode("utf-8")).hexdigest()[:16]
    assert field(contra, "discrepancy_id") == expected_id
    assert field(contra, "status") == "open"
    assert list(field(contra, "values")) == [LABEL_A, LABEL_B]
    assert list(field(contra, "observation_ids")) == [ids["x1"], ids["x2"]]
    assert list(field(contra, "source_ids")) == ["a", "b"]
    assert field(contra, "suggested_check") == (
        "These claims disagree: " + LABEL_A + " / " + LABEL_B + ". Check which one holds now."
    )


def test_only_relationship_pair_gives_relationship_label():
    ledger, _ = _build()
    detection = discrepancy_detector.detect(
        ledger, {"a": "ha", "b": "hb"}, now=NOW,
        contradictions=[[C, A]],
        **_detect_kwargs()
    )
    contras = [d for d in field(detection, "discrepancies") if field(d, "kind") == "contradiction"]
    assert len(contras) == 1
    assert list(field(contras[0], "values")) == [LABEL_A, LABEL_C]


def test_no_contradictions_gives_only_value_conflict():
    ledger, _ = _build()
    detection = discrepancy_detector.detect(
        ledger, {"a": "ha", "b": "hb"}, now=NOW,
        **_detect_kwargs()
    )
    assert _kinds_keys(detection) == [("value_conflict", D)]