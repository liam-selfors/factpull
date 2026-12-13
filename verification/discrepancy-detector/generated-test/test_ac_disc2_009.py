# hotdocs-criterion: sha256:3811be01393580984a7e9633fbd40fcbe400081dd35d9a509c0799f09d2f1621
import hashlib
import importlib.util
import json
import sys
from dataclasses import dataclass, field as dc_field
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


@dataclass(eq=True)
class _FallbackLedger:
    runs: list = dc_field(default_factory=list)
    observations: list = dc_field(default_factory=list)
    events: list = dc_field(default_factory=list)


def _ledger_class():
    try:
        gen = next(
            p for p in Path(discrepancy_detector.__file__).resolve().parents
            if p.name == "gen"
        )
    except StopIteration:
        return _FallbackLedger
    base = gen / "fact-ledger"
    path = base / "fact_ledger.py"
    if not path.is_file():
        path = base / "fact_ledger" / "__init__.py"
    if not path.is_file():
        return _FallbackLedger
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None) and \
            Path(existing.__file__).resolve() == path.resolve():
        mod = existing
    else:
        mod = load_module(str(path), "fact_ledger")
    return getattr(mod, "Ledger", _FallbackLedger)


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
                 _normalize(fact["relation"]), fact["target_type"],
                 _normalize(fact["target_name"])]
    return "|".join(parts)


def _h16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    return _h16("|".join([source_id, content_hash, model, prompt_version,
                          str(pass_no), output_digest]))


def _observation_id(run_id, fact):
    return _h16(run_id + "|" + json.dumps(fact, sort_keys=True,
                                          separators=(",", ":"),
                                          ensure_ascii=False))


def _fact(kind, entity_type, entity_name, source_id, attribute=None, value=None,
          value_type=None, target_type=None, target_name=None, relation=None):
    return {
        "kind": kind,
        "entity_type": entity_type,
        "entity_name": entity_name,
        "attribute": attribute,
        "value": value,
        "value_type": value_type,
        "target_type": target_type,
        "target_name": target_name,
        "relation": relation,
        "evidence": {"source_id": source_id, "location": None, "quote": "q",
                     "confidence": 0.9},
    }


A = "entity|action_item|reallocate cmp value to llodra"
B = "attribute|decision|deal allocation|owner"
C = "relationship|decision|deal allocation|decided_by|person|john llodra"
D = "attribute|risk|cmp|amount"
E = "entity|decision|original value"


def _build():
    ra_id = _run_id("a", "ha", "m", "p", 1, "da")
    rb_id = _run_id("b", "hb", "m", "p", 1, "db")
    runs = [
        {"run_id": ra_id, "kind": "extract", "source_id": "a", "content_hash": "ha",
         "model": "m", "prompt_version": "p", "pass_no": 1, "output_digest": "da",
         "started_at": "2026-12-01T00:00:00Z"},
        {"run_id": rb_id, "kind": "extract", "source_id": "b", "content_hash": "hb",
         "model": "m", "prompt_version": "p", "pass_no": 1, "output_digest": "db",
         "started_at": "2026-12-01T00:00:00Z"},
    ]
    specs = [
        ("x1", ra_id, _fact("entity", "action_item", "Reallocate CMP value to Llodra", "a"), None, None),
        ("x2", rb_id, _fact("attribute", "decision", "Deal allocation", "b",
                            attribute="owner", value="Jeff Ader", value_type="string"), None, None),
        ("x3", rb_id, _fact("relationship", "decision", "Deal allocation", "b",
                            relation="decided_by", target_type="person",
                            target_name="John Llodra"), None, None),
        ("x5", ra_id, _fact("attribute", "risk", "CMP", "a",
                            attribute="amount", value="$5 MM", value_type="string"), None, None),
        ("x4", rb_id, _fact("attribute", "decision", "Original value", "b",
                            attribute="value", value="$4 MM", value_type="string"), D, E),
        ("x6", rb_id, _fact("entity", "decision", "Original value", "b"), None, None),
    ]
    observations = []
    ids = {}
    for name, rid, fact, ck, ek in specs:
        oid = _observation_id(rid, fact)
        ids[name] = oid
        obs = {"observation_id": oid, "run_id": rid,
               "claim_key": ck if ck is not None else _claim_key(fact),
               "fact": fact, "message_id": None}
        if ek is not None:
            obs["entity_key"] = ek
        observations.append(obs)
    assert [o["claim_key"] for o in observations] == [A, B, C, D, D, E]
    Ledger = _ledger_class()
    ledger = Ledger(runs=runs, observations=observations, events=[])
    return ledger, ids


CURRENT = {"a": "ha", "b": "hb"}
NOW = "2026-12-10T10:00:00Z"


def test_ac_disc2_009_contradiction_filtering():
    ledger, ids = _build()
    det = discrepancy_detector.detect(
        ledger, CURRENT, now=NOW,
        contradictions=[[C, A], [B, A], [A, B], ["entity|x|missing", A], [A, A], [E, D]],
    )
    discs = list(field(det, "discrepancies"))
    assert [(field(d, "kind"), field(d, "claim_key")) for d in discs] == [
        ("value_conflict", D), ("contradiction", A)]

    con = discs[1]
    expected_id = _h16("contradiction|" + A + "||" + B)
    assert field(con, "discrepancy_id") == expected_id
    assert field(con, "discrepancy_id") == discrepancy_detector.discrepancy_id(
        "contradiction", A + "||" + B)
    assert field(con, "status") == "open"
    assert list(field(con, "values")) == [
        'action_item "Reallocate CMP value to Llodra"',
        'decision "Deal allocation": owner = jeff ader',
    ]
    assert list(field(con, "observation_ids")) == [ids["x1"], ids["x2"]]
    assert list(field(con, "source_ids")) == ["a", "b"]
    assert field(con, "suggested_check") == (
        'These claims disagree: action_item "Reallocate CMP value to Llodra" / '
        'decision "Deal allocation": owner = jeff ader. Check which one holds now.'
    )


def test_ac_disc2_009_relationship_label():
    ledger, _ids = _build()
    det = discrepancy_detector.detect(ledger, CURRENT, now=NOW, contradictions=[[C, A]])
    cons = [d for d in field(det, "discrepancies") if field(d, "kind") == "contradiction"]
    assert len(cons) == 1
    assert list(field(cons[0], "values")) == [
        'action_item "Reallocate CMP value to Llodra"',
        'decision "Deal allocation" decided_by "John Llodra"',
    ]


def test_ac_disc2_009_no_contradictions():
    ledger, _ids = _build()
    det = discrepancy_detector.detect(ledger, CURRENT, now=NOW)
    discs = list(field(det, "discrepancies"))
    assert [(field(d, "kind"), field(d, "claim_key")) for d in discs] == [
        ("value_conflict", D)]