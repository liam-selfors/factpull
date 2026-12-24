# hotdocs-criterion: sha256:1bbe407b216eeb957c9e3b563c4ba1ea1a6ce91e443b7ea59c5e9735d95ae71d
import hashlib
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


def _load_fact_ledger():
    gen = next(p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen")
    base = gen / "fact-ledger"
    path = base / "fact_ledger.py" if (base / "fact_ledger.py").is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fact_ledger")


STARTED = "2026-12-20T10:00:00Z"
NOW = "2026-12-20T11:00:00Z"

MATERIAL = "attribute|decision|case|material"
COLOURS = "attribute|decision|case|colours"
HEIGHT = "attribute|decision|case|height"


def _run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    text = "|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest])
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _make_run(source_id, content_hash, digest):
    return {
        "run_id": _run_id(source_id, content_hash, "m", "p", 1, digest),
        "kind": "extract",
        "source_id": source_id,
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": 1,
        "output_digest": digest,
        "started_at": STARTED,
    }


def _fact(source_id, attribute, value):
    return {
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


def _build_ledger(fl):
    r1 = _make_run("a", "ha", "da")
    r2 = _make_run("b", "hb", "db")
    specs = [
        ("o1", r1, "material", "mostly plastic"),
        ("o2", r2, "material", "plastic"),
        ("o3", r1, "colours", "1"),
        ("o4", r2, "colours", "yellow"),
        ("o5", r1, "height", "10 cm"),
        ("o6", r2, "height", "2.5 cm"),
    ]
    observations = []
    for oid, run, attribute, value in specs:
        fact = _fact(run["source_id"], attribute, value)
        observations.append({
            "observation_id": oid,
            "run_id": run["run_id"],
            "claim_key": fl.claim_key(fact),
            "fact": fact,
            "message_id": None,
        })
    return fl.Ledger(runs=[r1, r2], observations=observations, events=[])


def _claim(detection, key):
    matches = [c for c in field(detection, "claims") if field(c, "claim_key") == key]
    assert len(matches) == 1, key
    return matches[0]


def _values_of(detection, key):
    return sorted(field(v, "value") for v in field(detection, "values") if field(v, "claim_key") == key)


def _value_conflicts(detection):
    return [d for d in field(detection, "discrepancies") if field(d, "kind") == "value_conflict"]


def test_ac_disc2_013_judgments_same_and_different_suppress_value_conflict(tmp_path):
    fl = _load_fact_ledger()
    ledger = _build_ledger(fl)
    keys = [o["claim_key"] for o in ledger.observations]
    assert keys == [MATERIAL, MATERIAL, COLOURS, COLOURS, HEIGHT, HEIGHT]

    current = {"a": "ha", "b": "hb"}
    judgments = {
        MATERIAL: {"verdict": "same", "value": "Plastic"},
        COLOURS: {"verdict": "different", "value": None},
        HEIGHT: {"verdict": "conflict", "value": None},
    }
    repo_root = str(tmp_path)

    detection = discrepancy_detector.detect(
        ledger, current, now=NOW, judgments=judgments, repo_root=repo_root
    )

    conflicts = _value_conflicts(detection)
    assert len(conflicts) == 1
    assert field(conflicts[0], "claim_key") == HEIGHT
    assert list(field(conflicts[0], "values")) == ["10 cm", "2.5 cm"]

    assert field(_claim(detection, MATERIAL), "current_value") == "plastic"
    assert _values_of(detection, MATERIAL) == ["mostly plastic", "plastic"]

    assert field(_claim(detection, COLOURS), "current_value") == "1"

    detection2 = discrepancy_detector.detect(
        ledger, current, now=NOW, judgments=None, repo_root=repo_root
    )
    conflicts2 = _value_conflicts(detection2)
    assert len(conflicts2) == 3
    assert sorted(field(d, "claim_key") for d in conflicts2) == sorted([MATERIAL, COLOURS, HEIGHT])

    assert field(_claim(detection2, MATERIAL), "current_value") == "mostly plastic"