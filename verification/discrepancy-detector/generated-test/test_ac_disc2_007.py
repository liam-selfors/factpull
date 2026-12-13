# hotdocs-criterion: sha256:14387837f8a61d572a8bb473fbd73670a5ad66ea991116658a45943a4078d3af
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


def _tool_root():
    gen = next(p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def _fact_ledger():
    root = _tool_root()
    base = root / "gen" / "fact-ledger"
    path = base / "fact_ledger.py" if (base / "fact_ledger.py").is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "fact_ledger")


def _fact(kind, entity_type, entity_name, attribute=None, value=None, target_type=None,
          target_name=None, relation=None):
    return {
        "kind": kind,
        "entity_type": entity_type,
        "entity_name": entity_name,
        "attribute": attribute,
        "value": value,
        "value_type": "string" if kind == "attribute" else None,
        "target_type": target_type,
        "target_name": target_name,
        "relation": relation,
        "evidence": {"source_id": "s", "location": None, "quote": "q", "confidence": 0.9},
    }


def _build(fl, include_reopened):
    r1_id = fl.run_id("s", "h", "m", "p", 1, "d1")
    r2_id = fl.run_id("s", "h", "m", "p", 2, "d2")
    runs = [
        {"run_id": r1_id, "kind": "extract", "source_id": "s", "content_hash": "h", "model": "m",
         "prompt_version": "p", "pass_no": 1, "output_digest": "d1", "started_at": "2026-12-09T10:00:00Z"},
        {"run_id": r2_id, "kind": "extract", "source_id": "s", "content_hash": "h", "model": "m",
         "prompt_version": "p", "pass_no": 2, "output_digest": "d2", "started_at": "2026-12-09T10:00:01Z"},
    ]

    specs = []
    specs.append((r1_id, _fact("entity", "risk", "Delay"), {}))  # a1
    specs.append((r1_id, _fact("attribute", "risk", "Delay", attribute="cost", value="5k"), {}))  # a2
    specs.append((r1_id, _fact("relationship", "action_item", "Plan", relation="owned_by",
                               target_type="person", target_name="Ada"), {}))  # a3
    specs.append((r2_id, _fact("relationship", "action_item", "Plan", relation="owned_by",
                               target_type="person", target_name="Ada"), {}))  # a4
    specs.append((r1_id, _fact("relationship", "action_item", "Plan", relation="raised_by",
                               target_type="person", target_name="Bo"), {}))  # a5
    specs.append((r1_id, _fact("entity", "person", "Bo"), {}))  # a6
    specs.append((r1_id, _fact("entity", "person", "Cy"), {"entity_key": "entity|person|cyrus"}))  # a7
    specs.append((r1_id, _fact("entity", "person", "Cyrus"), {}))  # a8
    specs.append((r2_id, _fact("entity", "person", "Cyrus"), {}))  # a9
    specs.append((r1_id, _fact("relationship", "action_item", "Plan", relation="informs",
                               target_type="person", target_name="Cyrus"),
                  {"target_key": "entity|person|cy"}))  # a10
    specs.append((r1_id, _fact("attribute", "decision", "Case", attribute="material", value="plastic"), {}))  # b1
    specs.append((r2_id, _fact("attribute", "decision", "Case", attribute="material", value="rubber"), {}))  # b2

    observations = []
    for run, fact, extra in specs:
        fact = dict(fact)
        fact.update(extra)
        obs = {
            "observation_id": fl.observation_id(run, fact),
            "run_id": run,
            "claim_key": fl.claim_key(fact),
            "fact": fact,
            "message_id": None,
        }
        obs.update(extra)
        observations.append(obs)

    vc_id = discrepancy_detector.discrepancy_id("value_conflict", "attribute|decision|case|material")
    events = [
        {"event_id": "e1", "at": "2026-12-09T09:00:00Z", "discrepancy_id": vc_id, "action": "opened",
         "actor": "rule:detector", "note": None, "value": None, "fingerprint": "plastic|rubber"},
        {"event_id": "e2", "at": "2026-12-09T09:30:00Z", "discrepancy_id": vc_id, "action": "resolved",
         "actor": "person:liam", "note": None, "value": "rubber", "fingerprint": "plastic|rubber"},
    ]
    if include_reopened:
        events.append(
            {"event_id": "e3", "at": "2026-12-09T09:45:00Z", "discrepancy_id": vc_id, "action": "reopened",
             "actor": "rule:detector", "note": None, "value": None, "fingerprint": "metal|plastic"})
    return fl.Ledger(runs=runs, observations=observations, events=events), observations, vc_id


def _claim(detection, key):
    matches = [c for c in field(detection, "claims") if field(c, "claim_key") == key]
    assert len(matches) == 1, key
    return matches[0]


def test_ac_disc2_007_unstable_echo_suppression_and_reopened_resolution():
    fl = _fact_ledger()
    ledger, observations, vc_id = _build(fl, include_reopened=True)
    assert observations[6]["claim_key"] == "entity|person|cy"

    detection = discrepancy_detector.detect(
        ledger, {"s": "h"}, now="2026-12-09T11:00:00Z", repo_root=str(_tool_root()))
    discrepancies = field(detection, "discrepancies")

    unstable = [field(d, "claim_key") for d in discrepancies if field(d, "kind") == "unstable"]
    assert unstable == ["entity|risk|delay", "entity|person|bo", "entity|person|cy"]

    a2_key = observations[1]["claim_key"]
    a5_key = observations[4]["claim_key"]
    a10_key = observations[9]["claim_key"]
    for key in (a2_key, a5_key, a10_key):
        assert key not in unstable

    case_key = "attribute|decision|case|material"
    assert field(_claim(detection, case_key), "current_value") == "plastic"

    vcs = [d for d in discrepancies
           if field(d, "kind") == "value_conflict" and field(d, "claim_key") == case_key]
    assert len(vcs) == 1
    assert field(vcs[0], "discrepancy_id") == vc_id
    assert field(vcs[0], "status") == "open"

    assert [e for e in field(detection, "new_events") if field(e, "discrepancy_id") == vc_id] == []


def test_ac_disc2_007_without_reopened_resolution_holds():
    fl = _fact_ledger()
    ledger, _observations, vc_id = _build(fl, include_reopened=False)

    detection = discrepancy_detector.detect(
        ledger, {"s": "h"}, now="2026-12-09T11:00:00Z", repo_root=str(_tool_root()))
    discrepancies = field(detection, "discrepancies")

    case_key = "attribute|decision|case|material"
    vcs = [d for d in discrepancies
           if field(d, "kind") == "value_conflict" and field(d, "claim_key") == case_key]
    assert len(vcs) == 1
    assert field(vcs[0], "discrepancy_id") == vc_id
    assert field(vcs[0], "status") == "resolved"
    assert field(_claim(detection, case_key), "current_value") == "rubber"