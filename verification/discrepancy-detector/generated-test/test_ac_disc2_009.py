# hotdocs-criterion: sha256:a64d3521a6f7a879ea859a62a51955c3f47ea8e66242df537e9584fd544372a7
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


@dataclasses.dataclass(eq=True)
class _LocalLedger:
    runs: list
    observations: list
    events: list


def _ledger_class():
    try:
        parents = [p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen"]
        if not parents:
            return _LocalLedger
        base = parents[0] / "fact-ledger"
        if (base / "fact_ledger.py").is_file():
            path = base / "fact_ledger.py"
        elif (base / "fact_ledger" / "__init__.py").is_file():
            path = base / "fact_ledger" / "__init__.py"
        else:
            return _LocalLedger
        existing = sys.modules.get("fact_ledger")
        if existing is not None and getattr(existing, "__file__", None):
            if Path(existing.__file__).resolve() == path.resolve():
                return existing.Ledger
        return load_module(str(path), "fact_ledger").Ledger
    except Exception:
        return _LocalLedger


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def _claim_key(fact):
    kind = fact["kind"]
    if kind == "entity":
        parts = ["entity", fact["entity_type"], _normalize(fact["entity_name"])]
    elif kind == "attribute":
        parts = ["attribute", fact["entity_type"], _normalize(fact["entity_name"]), _normalize(fact["attribute"])]
    else:
        parts = [
            "relationship",
            fact["entity_type"],
            _normalize(fact["entity_name"]),
            _normalize(fact["relation"]),
            fact["target_type"],
            _normalize(fact["target_name"]),
        ]
    return "|".join(parts)


def _run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    return _sha16("|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest]))


def _observation_id(run_id, fact):
    return _sha16(run_id + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


def _evidence(source_id):
    return {"source_id": source_id, "location": None, "quote": "q", "confidence": 0.9}


def _fact(kind, entity_type, name, source_id, attribute=None, value=None, value_type=None,
          target_type=None, target_name=None, relation=None):
    return {
        "kind": kind,
        "entity_type": entity_type,
        "entity_name": name,
        "attribute": attribute,
        "value": value,
        "value_type": value_type,
        "target_type": target_type,
        "target_name": target_name,
        "relation": relation,
        "evidence": _evidence(source_id),
    }


A = "entity|action_item|reallocate cmp value to llodra"
B = "attribute|decision|deal allocation|owner"
C = "relationship|decision|deal allocation|decided_by|person|john llodra"
D = "attribute|risk|cmp|amount"
E = "entity|decision|original value"

NOW = "2026-12-10T10:00:00Z"
CURRENT = {"a": "ha", "b": "hb"}


def _build():
    ra_id = _run_id("a", "ha", "m", "p", 1, "da")
    rb_id = _run_id("b", "hb", "m", "p", 1, "db")
    runs = [
        {
            "run_id": ra_id, "kind": "extract", "source_id": "a", "content_hash": "ha",
            "model": "m", "prompt_version": "p", "pass_no": 1, "output_digest": "da",
            "started_at": "2026-12-01T00:00:00Z",
        },
        {
            "run_id": rb_id, "kind": "extract", "source_id": "b", "content_hash": "hb",
            "model": "m", "prompt_version": "p", "pass_no": 1, "output_digest": "db",
            "started_at": "2026-12-01T00:00:00Z",
        },
    ]

    def obs(run, fact, claim_key=None, extra=None):
        o = {
            "observation_id": _observation_id(run, fact),
            "run_id": run,
            "claim_key": claim_key if claim_key is not None else _claim_key(fact),
            "fact": fact,
            "message_id": None,
        }
        if extra:
            o.update(extra)
        return o

    x1 = obs(ra_id, _fact("entity", "action_item", "Reallocate CMP value to Llodra", "a"))
    x2 = obs(rb_id, _fact("attribute", "decision", "Deal allocation", "b",
                          attribute="owner", value="Jeff Ader", value_type="string"))
    x3 = obs(rb_id, _fact("relationship", "decision", "Deal allocation", "b",
                          relation="decided_by", target_type="person", target_name="John Llodra"))
    x5 = obs(ra_id, _fact("attribute", "risk", "CMP", "a",
                          attribute="amount", value="$5 MM", value_type="string"))
    x4 = obs(
        rb_id,
        _fact("attribute", "decision", "Original value", "b",
              attribute="value", value="$4 MM", value_type="string"),
        claim_key="attribute|risk|cmp|amount",
        extra={"entity_key": "entity|decision|original value"},
    )
    x6 = obs(rb_id, _fact("entity", "decision", "Original value", "b"))
    ledger_cls = _ledger_class()
    ledger = ledger_cls(runs=runs, observations=[x1, x2, x3, x5, x4, x6], events=[])
    return ledger, {"x1": x1, "x2": x2, "x3": x3, "x4": x4, "x5": x5, "x6": x6}


def _detect(ledger, contradictions, repo_root):
    return discrepancy_detector.detect(
        ledger, dict(CURRENT), now=NOW, contradictions=contradictions, repo_root=repo_root
    )


def test_ac_disc2_009_contradiction_filtering_and_fields(tmp_path):
    ledger, xs = _build()
    assert _claim_key(xs["x1"]["fact"]) == A
    assert _claim_key(xs["x2"]["fact"]) == B
    assert _claim_key(xs["x3"]["fact"]) == C
    assert _claim_key(xs["x5"]["fact"]) == D
    assert _claim_key(xs["x6"]["fact"]) == E

    detection = _detect(
        ledger,
        [[C, A], [B, A], [A, B], ["entity|x|missing", A], [A, A], [E, D]],
        str(tmp_path),
    )
    discs = field(detection, "discrepancies")
    pairs = [(field(d, "kind"), field(d, "claim_key")) for d in discs]
    assert pairs == [("value_conflict", D), ("contradiction", A)]

    contra = discs[1]
    assert field(contra, "discrepancy_id") == discrepancy_detector.discrepancy_id("contradiction", A + "||" + B)
    assert field(contra, "discrepancy_id") == _sha16("contradiction|" + A + "||" + B)
    assert field(contra, "status") == "open"
    assert list(field(contra, "values")) == [
        'action_item "Reallocate CMP value to Llodra"',
        'decision "Deal allocation": owner = jeff ader',
    ]
    assert list(field(contra, "observation_ids")) == [
        xs["x1"]["observation_id"],
        xs["x2"]["observation_id"],
    ]
    assert list(field(contra, "source_ids")) == ["a", "b"]
    assert field(contra, "suggested_check") == (
        'These claims disagree: action_item "Reallocate CMP value to Llodra" / '
        'decision "Deal allocation": owner = jeff ader. Check which one holds now.'
    )


def test_ac_disc2_009_relationship_label_when_only_c_a(tmp_path):
    ledger, xs = _build()
    detection = _detect(ledger, [[C, A]], str(tmp_path))
    discs = field(detection, "discrepancies")
    contras = [d for d in discs if field(d, "kind") == "contradiction"]
    assert len(contras) == 1
    assert list(field(contras[0], "values")) == [
        'action_item "Reallocate CMP value to Llodra"',
        'decision "Deal allocation" decided_by "John Llodra"',
    ]


def test_ac_disc2_009_no_contradictions_only_value_conflict(tmp_path):
    ledger, xs = _build()
    detection = discrepancy_detector.detect(ledger, dict(CURRENT), now=NOW, repo_root=str(tmp_path))
    discs = field(detection, "discrepancies")
    pairs = [(field(d, "kind"), field(d, "claim_key")) for d in discs]
    assert pairs == [("value_conflict", D)]