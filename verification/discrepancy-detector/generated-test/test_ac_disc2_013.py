# hotdocs-criterion: sha256:80f53b8229b569bab8f1523fd9af1e8ceb8ea6707cf2fef85b8f51eca9449e7b
import dataclasses
import hashlib
import importlib.util
import json
import os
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


def _gen_dirs():
    dirs = []
    cwd_gen = Path(os.getcwd()) / "gen"
    if (cwd_gen / "fact-ledger").is_dir():
        dirs.append(cwd_gen)
    try:
        for p in Path(discrepancy_detector.__file__).resolve().parents:
            if p.name == "gen":
                dirs.append(p)
                break
    except Exception:
        pass
    return dirs


def _fact_ledger():
    for gen in _gen_dirs():
        base = gen / "fact-ledger"
        path = base / "fact_ledger.py"
        if not path.is_file():
            path = base / "fact_ledger" / "__init__.py"
        if not path.is_file():
            continue
        existing = sys.modules.get("fact_ledger")
        if existing is not None:
            f = getattr(existing, "__file__", None)
            if f and os.path.realpath(f) == os.path.realpath(str(path)):
                return existing
        try:
            return load_module(str(path), "fact_ledger")
        except Exception:
            continue
    return None


@dataclasses.dataclass(eq=True)
class _LocalLedger:
    runs: list
    observations: list
    events: list


def _make_ledger(runs, observations, events):
    fl = _fact_ledger()
    if fl is not None and hasattr(fl, "Ledger"):
        return fl.Ledger(runs=runs, observations=observations, events=events)
    return _LocalLedger(runs=runs, observations=observations, events=events)


def _normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def _claim_key(fact):
    return "|".join(
        ["attribute", fact["entity_type"], _normalize(fact["entity_name"]), _normalize(fact["attribute"])]
    )


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    return _sha16("|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest]))


def _observation_id(run_id, fact):
    return _sha16(run_id + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


STARTED = "2026-12-20T10:00:00Z"
NOW = "2026-12-20T11:00:00Z"


def _run(source_id, content_hash):
    digest = "digest-" + source_id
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


def _obs(run, attribute, value):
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
            "source_id": run["source_id"],
            "location": None,
            "quote": "q",
            "confidence": 0.9,
        },
    }
    return {
        "observation_id": _observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": _claim_key(fact),
        "fact": fact,
        "message_id": None,
    }


def _ledger():
    r1 = _run("a", "ha")
    r2 = _run("b", "hb")
    observations = [
        _obs(r1, "material", "mostly plastic"),
        _obs(r2, "material", "plastic"),
        _obs(r1, "colours", "1"),
        _obs(r2, "colours", "yellow"),
        _obs(r1, "height", "10 cm"),
        _obs(r2, "height", "2.5 cm"),
    ]
    return _make_ledger([r1, r2], observations, [])


MATERIAL = "attribute|decision|case|material"
COLOURS = "attribute|decision|case|colours"
HEIGHT = "attribute|decision|case|height"
CURRENT = {"a": "ha", "b": "hb"}


def _claim(detection, key):
    matches = [c for c in field(detection, "claims") if field(c, "claim_key") == key]
    assert len(matches) == 1, (key, field(detection, "claims"))
    return matches[0]


def _value_conflicts(detection):
    return [d for d in field(detection, "discrepancies") if field(d, "kind") == "value_conflict"]


def test_judgments_suppress_conflicts_and_set_current_values():
    ledger = _ledger()
    judgments = {
        MATERIAL: {"verdict": "same", "value": "Plastic"},
        COLOURS: {"verdict": "different", "value": None},
        HEIGHT: {"verdict": "conflict", "value": None},
    }
    detection = discrepancy_detector.detect(ledger, dict(CURRENT), now=NOW, judgments=judgments)

    conflicts = _value_conflicts(detection)
    assert len(conflicts) == 1, conflicts
    assert field(conflicts[0], "claim_key") == HEIGHT
    assert list(field(conflicts[0], "values")) == ["10 cm", "2.5 cm"]

    material = _claim(detection, MATERIAL)
    assert field(material, "current_value") == "plastic"
    material_values = sorted(
        field(v, "value") for v in field(detection, "values") if field(v, "claim_key") == MATERIAL
    )
    assert material_values == ["mostly plastic", "plastic"]

    colours = _claim(detection, COLOURS)
    assert field(colours, "current_value") == "1"


def test_without_judgments_all_three_conflict():
    ledger = _ledger()
    detection = discrepancy_detector.detect(ledger, dict(CURRENT), now=NOW, judgments=None)

    conflicts = _value_conflicts(detection)
    assert len(conflicts) == 3, conflicts
    assert sorted(field(d, "claim_key") for d in conflicts) == sorted([MATERIAL, COLOURS, HEIGHT])

    material = _claim(detection, MATERIAL)
    assert field(material, "current_value") == "mostly plastic"