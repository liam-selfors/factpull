# hotdocs-criterion: sha256:a08ada7c2d00d752bb748a62cdb841be5105ffbc32fe2ebb45381787c93dd3f9
import importlib.util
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


def _candidate_roots():
    roots = []
    roots.append(Path(os.getcwd()).resolve())
    here = Path(discrepancy_detector.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            roots.append(p.parent)
            break
    # sibling layout: <root>/gen/discrepancy-detector/discrepancy_detector.py
    if len(here.parents) >= 3:
        roots.append(here.parents[2])
    out = []
    for r in roots:
        if r not in out:
            out.append(r)
    return out


def _find_fact_ledger():
    for root in _candidate_roots():
        base = root / "gen" / "fact-ledger"
        flat = base / "fact_ledger.py"
        pkg = base / "fact_ledger" / "__init__.py"
        if flat.is_file():
            return root, flat
        if pkg.is_file():
            return root, pkg
    here = Path(discrepancy_detector.__file__).resolve()
    sib = here.parent.parent / "fact-ledger"
    if (sib / "fact_ledger.py").is_file():
        return here.parent.parent.parent, sib / "fact_ledger.py"
    if (sib / "fact_ledger" / "__init__.py").is_file():
        return here.parent.parent.parent, sib / "fact_ledger" / "__init__.py"
    raise AssertionError("fact-ledger module not found")


def _fact_ledger():
    root, path = _find_fact_ledger()
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
                return root, existing
        except Exception:
            pass
    return root, load_module(str(path), "fact_ledger")


A = "entity|action_item|reallocate cmp value to llodra"
B = "attribute|decision|deal allocation|owner"
C = "relationship|decision|deal allocation|decided_by|person|john llodra"
D = "attribute|risk|cmp|amount"
E = "entity|decision|original value"

NOW = "2026-12-10T10:00:00Z"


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


def _build():
    root, fl = _fact_ledger()
    ra_id = fl.run_id("a", "ha", "m", "p", 1, "da")
    rb_id = fl.run_id("b", "hb", "m", "p", 1, "db")
    runs = [
        {"run_id": ra_id, "kind": "extract", "source_id": "a", "content_hash": "ha",
         "model": "m", "prompt_version": "p", "pass_no": 1, "output_digest": "da",
         "started_at": "2026-12-01T10:00:00Z"},
        {"run_id": rb_id, "kind": "extract", "source_id": "b", "content_hash": "hb",
         "model": "m", "prompt_version": "p", "pass_no": 1, "output_digest": "db",
         "started_at": "2026-12-01T10:00:00Z"},
    ]

    def obs(run_id, fact, claim_key=None, entity_key=None):
        o = {
            "observation_id": fl.observation_id(run_id, fact),
            "run_id": run_id,
            "claim_key": claim_key if claim_key is not None else fl.claim_key(fact),
            "fact": fact,
            "message_id": None,
        }
        if entity_key is not None:
            o["entity_key"] = entity_key
        return o

    x1 = obs(ra_id, _entity("action_item", "Reallocate CMP value to Llodra", "a"))
    x2 = obs(rb_id, _attribute("decision", "Deal allocation", "owner", "Jeff Ader", "b"))
    x3 = obs(rb_id, _relationship("decision", "Deal allocation", "decided_by", "person", "John Llodra", "b"))
    x5 = obs(ra_id, _attribute("risk", "CMP", "amount", "$5 MM", "a"))
    x4 = obs(rb_id, _attribute("decision", "Original value", "value", "$4 MM", "b"),
             claim_key=D, entity_key=E)
    x6 = obs(rb_id, _entity("decision", "Original value", "b"))

    assert x1["claim_key"] == A
    assert x2["claim_key"] == B
    assert x3["claim_key"] == C
    assert x5["claim_key"] == D
    assert x6["claim_key"] == E

    observations = [x1, x2, x3, x5, x4, x6]
    ledger = fl.Ledger(runs=runs, observations=observations, events=[])
    return root, ledger, {"x1": x1, "x2": x2, "x3": x3, "x4": x4, "x5": x5, "x6": x6}


def _detect(root, ledger, contradictions):
    return discrepancy_detector.detect(
        ledger, {"a": "ha", "b": "hb"}, now=NOW,
        contradictions=contradictions, repo_root=str(root),
    )


def test_ac_disc2_009_contradiction_pairs_filtered_and_grouped():
    root, ledger, x = _build()
    det = _detect(root, ledger, [[C, A], [B, A], [A, B], ["entity|x|missing", A], [A, A], [E, D]])
    discs = field(det, "discrepancies")
    assert [(field(d, "kind"), field(d, "claim_key")) for d in discs] == [
        ("value_conflict", D),
        ("contradiction", A),
    ]
    con = discs[1]
    assert field(con, "discrepancy_id") == discrepancy_detector.discrepancy_id("contradiction", A + "||" + B)
    assert field(con, "status") == "open"
    assert list(field(con, "values")) == [
        'action_item "Reallocate CMP value to Llodra"',
        'decision "Deal allocation": owner = jeff ader',
    ]
    assert list(field(con, "observation_ids")) == [x["x1"]["observation_id"], x["x2"]["observation_id"]]
    assert list(field(con, "source_ids")) == ["a", "b"]
    assert field(con, "suggested_check") == (
        'These claims disagree: action_item "Reallocate CMP value to Llodra" / '
        'decision "Deal allocation": owner = jeff ader. Check which one holds now.'
    )


def test_ac_disc2_009_relationship_label():
    root, ledger, _ = _build()
    det = _detect(root, ledger, [[C, A]])
    cons = [d for d in field(det, "discrepancies") if field(d, "kind") == "contradiction"]
    assert len(cons) == 1
    assert list(field(cons[0], "values")) == [
        'action_item "Reallocate CMP value to Llodra"',
        'decision "Deal allocation" decided_by "John Llodra"',
    ]


def test_ac_disc2_009_no_contradictions():
    root, ledger, _ = _build()
    det = _detect(root, ledger, [])
    discs = field(det, "discrepancies")
    assert [(field(d, "kind"), field(d, "claim_key")) for d in discs] == [("value_conflict", D)]