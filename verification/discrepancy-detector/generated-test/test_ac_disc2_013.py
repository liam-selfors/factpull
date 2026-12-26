# hotdocs-criterion: sha256:7c598c0650adb6a2c02af9efc7e2be1543e7214b07f090de48d20379ddbee93a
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


def _fact_ledger():
    gen = next(p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen")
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


STARTED = "2026-12-20T10:00:00Z"
NOW = "2026-12-20T11:00:00Z"

MAT = "attribute|decision|case|material"
COL = "attribute|decision|case|colours"
HEI = "attribute|decision|case|height"


def _run(run_id, source_id, content_hash):
    return {
        "run_id": run_id,
        "kind": "extract",
        "source_id": source_id,
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": 1,
        "output_digest": "d-" + run_id,
        "started_at": STARTED,
    }


def _obs(fl, obs_id, run_id, source_id, attribute, value):
    fact = {
        "kind": "attribute",
        "entity_type": "decision",
        "entity_name": "Case",
        "attribute": attribute,
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": source_id,
            "location": None,
            "quote": "q",
            "confidence": 0.9,
        },
    }
    return {
        "observation_id": obs_id,
        "run_id": run_id,
        "claim_key": fl.claim_key(fact),
        "fact": fact,
        "message_id": None,
    }


def _ledger():
    fl = _fact_ledger()
    runs = [_run("r1", "a", "ha"), _run("r2", "b", "hb")]
    observations = [
        _obs(fl, "o1", "r1", "a", "material", "mostly plastic"),
        _obs(fl, "o2", "r2", "b", "material", "plastic"),
        _obs(fl, "o3", "r1", "a", "colours", "1"),
        _obs(fl, "o4", "r2", "b", "colours", "yellow"),
        _obs(fl, "o5", "r1", "a", "height", "10 cm"),
        _obs(fl, "o6", "r2", "b", "height", "2.5 cm"),
    ]
    for o in observations:
        assert o["claim_key"] in (MAT, COL, HEI)
    return fl.Ledger(runs=runs, observations=observations, events=[])


def _claim(detection, key):
    matches = [c for c in field(detection, "claims") if field(c, "claim_key") == key]
    assert len(matches) == 1, key
    return matches[0]


def _value_conflicts(detection):
    return [d for d in field(detection, "discrepancies") if field(d, "kind") == "value_conflict"]


def test_ac_disc2_013_judgments_and_standing_values():
    ledger = _ledger()
    current = {"a": "ha", "b": "hb"}
    judgments = {
        MAT: {"verdict": "same", "value": "Plastic"},
        COL: {"verdict": "different", "value": None},
        HEI: {"verdict": "conflict", "value": None},
    }
    detection = discrepancy_detector.detect(ledger, current, now=NOW, judgments=judgments)

    conflicts = _value_conflicts(detection)
    assert len(conflicts) == 1
    assert field(conflicts[0], "claim_key") == HEI
    assert list(field(conflicts[0], "values")) == ["10 cm", "2.5 cm"]

    material = _claim(detection, MAT)
    assert field(material, "current_value") == "plastic"
    mat_values = [field(v, "value") for v in field(detection, "values") if field(v, "claim_key") == MAT]
    assert mat_values == ["mostly plastic", "plastic"]

    colours = _claim(detection, COL)
    assert field(colours, "current_value") == "1"

    detection2 = discrepancy_detector.detect(ledger, current, now=NOW, judgments=None)
    conflicts2 = _value_conflicts(detection2)
    assert len(conflicts2) == 3
    assert sorted(field(d, "claim_key") for d in conflicts2) == sorted([MAT, COL, HEI])

    material2 = _claim(detection2, MAT)
    assert field(material2, "current_value") == "mostly plastic"