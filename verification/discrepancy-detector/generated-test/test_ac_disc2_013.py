# hotdocs-criterion: sha256:f6913c05d03c7e18e122c3e805cc44a9d40c5ed73ea8e516db95875d117ca157
"""AC-DISC2-013: judgments decide whether differing values conflict, and the
judged value is the current value only for a `same` verdict."""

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


def _fact_ledger():
    gen = next(p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen")
    base = gen / "fact-ledger"
    flat = base / "fact_ledger.py"
    path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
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
HGT = "attribute|decision|case|height"


def _build(fl):
    runs = []
    run_ids = {}
    for name, src, h, digest in (("r1", "a", "ha", "d1"), ("r2", "b", "hb", "d2")):
        rid = fl.run_id(src, h, "m", "p", 1, digest)
        run_ids[name] = rid
        runs.append({
            "run_id": rid,
            "kind": "extract",
            "source_id": src,
            "content_hash": h,
            "model": "m",
            "prompt_version": "p",
            "pass_no": 1,
            "output_digest": digest,
            "started_at": STARTED,
        })
    src_of = {"r1": "a", "r2": "b"}
    specs = [
        ("r1", "material", "mostly plastic"),
        ("r2", "material", "plastic"),
        ("r1", "colours", "1"),
        ("r2", "colours", "yellow"),
        ("r1", "height", "10 cm"),
        ("r2", "height", "2.5 cm"),
    ]
    observations = []
    for run_name, attr, value in specs:
        fact = {
            "kind": "attribute",
            "entity_type": "decision",
            "entity_name": "Case",
            "attribute": attr,
            "value": value,
            "value_type": "string",
            "target_type": None,
            "target_name": None,
            "relation": None,
            "evidence": {
                "source_id": src_of[run_name],
                "location": None,
                "quote": "q",
                "confidence": 0.9,
            },
        }
        rid = run_ids[run_name]
        observations.append({
            "observation_id": fl.observation_id(rid, fact),
            "run_id": rid,
            "claim_key": fl.claim_key(fact),
            "fact": fact,
            "message_id": None,
        })
    return fl.Ledger(runs=runs, observations=observations, events=[])


def _claim(detection, key):
    matches = [c for c in field(detection, "claims") if field(c, "claim_key") == key]
    assert len(matches) == 1, key
    return matches[0]


def _conflicts(detection):
    return [d for d in field(detection, "discrepancies") if field(d, "kind") == "value_conflict"]


def test_ac_disc2_013(tmp_path):
    fl = _fact_ledger()
    ledger = _build(fl)
    keys = [field(o, "claim_key") for o in ledger.observations]
    assert keys == [MAT, MAT, COL, COL, HGT, HGT]
    current = {"a": "ha", "b": "hb"}

    judgments = {
        MAT: {"verdict": "same", "value": "Plastic"},
        COL: {"verdict": "different", "value": None},
        HGT: {"verdict": "conflict", "value": None},
    }
    det = discrepancy_detector.detect(
        ledger, current, now=NOW, judgments=judgments, repo_root=str(tmp_path)
    )

    conflicts = _conflicts(det)
    assert len(conflicts) == 1
    assert field(conflicts[0], "claim_key") == HGT
    assert list(field(conflicts[0], "values")) == ["10 cm", "2.5 cm"]

    assert field(_claim(det, MAT), "current_value") == "plastic"
    mat_values = [field(v, "value") for v in field(det, "values") if field(v, "claim_key") == MAT]
    assert sorted(mat_values) == ["mostly plastic", "plastic"]

    assert field(_claim(det, COL), "current_value") == "1"

    det2 = discrepancy_detector.detect(
        ledger, current, now=NOW, judgments=None, repo_root=str(tmp_path)
    )
    conflicts2 = _conflicts(det2)
    assert len(conflicts2) == 3
    assert sorted(field(d, "claim_key") for d in conflicts2) == sorted([MAT, COL, HGT])
    assert field(_claim(det2, MAT), "current_value") == "mostly plastic"