# hotdocs-criterion: sha256:fce01fbb2e15602e53eda2cdcd9a96e96ea6144fc3bbaafb2f37bb5f9974544e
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


def _gen_dir():
    return next(p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen")


def _fact_ledger():
    gen = _gen_dir()
    base = gen / "fact-ledger"
    path = base / "fact_ledger.py" if (base / "fact_ledger.py").is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "fact_ledger")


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


def test_ac_disc2_010_cross_source_findings():
    fl = _fact_ledger()
    repo_root = str(_gen_dir().parent)

    rid = fl.run_id("m", "h", "m", "p", 1, "digest")
    run = {
        "run_id": rid,
        "kind": "extract",
        "source_id": "m",
        "content_hash": "h",
        "model": "m",
        "prompt_version": "p",
        "pass_no": 1,
        "output_digest": "digest",
        "started_at": "2026-12-01T00:00:00Z",
    }

    f1 = _fact("attribute", "decision", "Case", attribute="material", value="Plastic", value_type="string")
    f2 = _fact("entity", "risk", "Delay")
    f3 = _fact("entity", "decision", "Case")

    def obs(fact):
        return {
            "observation_id": fl.observation_id(rid, fact),
            "run_id": rid,
            "claim_key": fl.claim_key(fact),
            "fact": fact,
            "message_id": None,
        }

    y1, y2, y3 = obs(f1), obs(f2), obs(f3)
    ledger = fl.Ledger(runs=[run], observations=[y1, y2, y3], events=[])

    K = "attribute|decision|case|material"
    assert y1["claim_key"] == K

    now = "2026-12-12T10:00:00Z"
    cross = [
        {"claim_key": K, "source_id": "sources/spec.csv", "entity": "spec", "row": 1, "column": "choice",
         "value": "rubber", "confidence": 0.9},
        {"claim_key": K, "source_id": "sources/spec.csv", "entity": "spec", "row": 1, "column": "item",
         "value": "x", "confidence": 0.8},
        {"claim_key": "entity|decision|case", "source_id": "sources/spec.csv", "entity": "spec", "row": 1,
         "column": "choice", "value": "rubber", "confidence": 0.9},
        {"claim_key": "entity|decision|case", "source_id": "sources/spec.csv", "entity": "spec", "row": 2,
         "column": "choice", "value": "metal", "confidence": 0.9},
        {"claim_key": "entity|x|missing", "source_id": "s", "entity": "t", "row": 1, "column": "c",
         "value": "v", "confidence": 0.9},
        {"claim_key": "entity|risk|delay", "source_id": "sources/plan.csv", "entity": "plan", "row": 3,
         "column": "status", "value": "none", "confidence": 0.9},
    ]

    result = discrepancy_detector.detect(ledger, {"m": "h"}, now=now, cross_source=cross, repo_root=repo_root)
    discs = list(field(result, "discrepancies"))

    assert len(discs) == 3
    for d in discs:
        assert field(d, "kind") == "cross_source"
        assert field(d, "status") == "open"

    d1, d2, d3 = discs

    assert field(d1, "claim_key") == K
    assert field(d1, "discrepancy_id") == discrepancy_detector.discrepancy_id(
        "cross_source", K + "||sources/spec.csv#spec:1")
    assert list(field(d1, "values")) == ['decision "Case": material = plastic', "spec row 1: choice = rubber"]
    assert list(field(d1, "observation_ids")) == [y1["observation_id"]]
    assert list(field(d1, "source_ids")) == ["m", "sources/spec.csv"]
    assert field(d1, "suggested_check") == (
        'The conversations say decision "Case": material = plastic; sources/spec.csv row 1 has '
        'choice = "rubber". Check which is right and correct the other.'
    )

    assert field(d2, "claim_key") == "entity|decision|case"
    assert list(field(d2, "values")) == ['decision "Case"', "spec row 2: choice = metal"]
    assert field(d2, "discrepancy_id") == discrepancy_detector.discrepancy_id(
        "cross_source", "entity|decision|case||sources/spec.csv#spec:2")

    assert field(d3, "claim_key") == "entity|risk|delay"
    assert list(field(d3, "values")) == ["plan row 3: status = none", 'risk "Delay"']
    assert field(d3, "discrepancy_id") == discrepancy_detector.discrepancy_id(
        "cross_source", "entity|risk|delay||sources/plan.csv#plan:3")

    events = list(field(result, "new_events"))
    assert len(events) == 3
    assert [field(e, "action") for e in events] == ["opened", "opened", "opened"]
    assert sorted(field(e, "discrepancy_id") for e in events) == sorted(
        field(d, "discrepancy_id") for d in discs)