# hotdocs-criterion: sha256:a0c3797cba86422e9c38ae46581c5309b710c36202dd5146f0c0f855244d70df
import hashlib
import importlib.util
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


def _tool_gen():
    return next(
        p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen"
    )


def _load_fact_ledger():
    base = _tool_gen() / "fact-ledger"
    path = base / "fact_ledger.py"
    if not path.is_file():
        path = base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fact_ledger")


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _evidence():
    return {"source_id": "m", "location": None, "quote": "q", "confidence": 0.9}


def _fact(kind, entity_type, entity_name, attribute=None, value=None, value_type=None):
    return {
        "kind": kind,
        "entity_type": entity_type,
        "entity_name": entity_name,
        "attribute": attribute,
        "value": value,
        "value_type": value_type,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": _evidence(),
    }


def test_ac_disc2_010_cross_source_entity_finding_covered_by_attribute_is_skipped():
    fl = _load_fact_ledger()
    repo_root = str(_tool_gen().parent)

    r1 = fl.run_id("m", "h", "m", "p", 1, "d1")
    run = {
        "run_id": r1,
        "kind": "extract",
        "source_id": "m",
        "content_hash": "h",
        "model": "m",
        "prompt_version": "p",
        "pass_no": 1,
        "output_digest": "d1",
        "started_at": "2026-12-01T00:00:00Z",
    }

    f1 = _fact("attribute", "decision", "Case", attribute="material", value="Plastic", value_type="string")
    f2 = _fact("entity", "risk", "Delay")
    f3 = _fact("entity", "decision", "Case")

    observations = []
    for f in (f1, f2, f3):
        observations.append(
            {
                "observation_id": fl.observation_id(r1, f),
                "run_id": r1,
                "claim_key": fl.claim_key(f),
                "fact": f,
                "message_id": None,
            }
        )
    y1_id = observations[0]["observation_id"]
    y2_id = observations[1]["observation_id"]
    y3_id = observations[2]["observation_id"]

    ledger = fl.Ledger(runs=[run], observations=observations, events=[])

    K = "attribute|decision|case|material"
    assert fl.claim_key(f1) == K

    cross_source = [
        {"claim_key": K, "source_id": "sources/spec.csv", "entity": "spec", "row": 1,
         "column": "choice", "value": "rubber", "confidence": 0.9},
        {"claim_key": K, "source_id": "sources/spec.csv", "entity": "spec", "row": 1,
         "column": "item", "value": "x", "confidence": 0.8},
        {"claim_key": "entity|decision|case", "source_id": "sources/spec.csv", "entity": "spec", "row": 1,
         "column": "choice", "value": "rubber", "confidence": 0.9},
        {"claim_key": "entity|decision|case", "source_id": "sources/spec.csv", "entity": "spec", "row": 2,
         "column": "choice", "value": "metal", "confidence": 0.9},
        {"claim_key": "entity|x|missing", "source_id": "s", "entity": "t", "row": 1,
         "column": "c", "value": "v", "confidence": 0.9},
        {"claim_key": "entity|risk|delay", "source_id": "sources/plan.csv", "entity": "plan", "row": 3,
         "column": "status", "value": "none", "confidence": 0.9},
    ]

    result = discrepancy_detector.detect(
        ledger,
        {"m": "h"},
        now="2026-12-12T10:00:00Z",
        cross_source=cross_source,
        repo_root=repo_root,
    )

    discs = list(field(result, "discrepancies"))
    assert len(discs) == 3
    for d in discs:
        assert field(d, "kind") == "cross_source"
        assert field(d, "status") == "open"

    first, second, third = discs

    assert field(first, "claim_key") == K
    expected_first_id = discrepancy_detector.discrepancy_id("cross_source", K + "||sources/spec.csv#spec:1")
    assert expected_first_id == _sha16("cross_source|" + K + "||sources/spec.csv#spec:1")
    assert field(first, "discrepancy_id") == expected_first_id
    assert list(field(first, "values")) == ['decision "Case": material = plastic', "spec row 1: choice = rubber"]
    assert list(field(first, "observation_ids")) == [y1_id]
    assert list(field(first, "source_ids")) == ["m", "sources/spec.csv"]
    assert field(first, "suggested_check") == (
        'The conversations say decision "Case": material = plastic; sources/spec.csv row 1 has choice = "rubber". '
        "Check which is right and correct the other."
    )

    assert field(second, "claim_key") == "entity|decision|case"
    assert list(field(second, "values")) == ['decision "Case"', "spec row 2: choice = metal"]
    assert field(second, "discrepancy_id") == discrepancy_detector.discrepancy_id(
        "cross_source", "entity|decision|case||sources/spec.csv#spec:2"
    )
    assert list(field(second, "observation_ids")) == [y3_id]

    assert field(third, "claim_key") == "entity|risk|delay"
    assert list(field(third, "values")) == ["plan row 3: status = none", 'risk "Delay"']
    assert field(third, "discrepancy_id") == discrepancy_detector.discrepancy_id(
        "cross_source", "entity|risk|delay||sources/plan.csv#plan:3"
    )
    assert list(field(third, "observation_ids")) == [y2_id]

    events = list(field(result, "new_events"))
    assert len(events) == 3
    assert [field(e, "action") for e in events] == ["opened", "opened", "opened"]
    assert sorted(field(e, "discrepancy_id") for e in events) == sorted(
        field(d, "discrepancy_id") for d in discs
    )