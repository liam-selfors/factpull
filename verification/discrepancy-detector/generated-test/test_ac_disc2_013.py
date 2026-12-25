# hotdocs-criterion: sha256:382b75765ae5108e434212078e2ffb93a61b0c7c70f45d5898e8d095c27c1299
"""AC-DISC2-013: judged values suppress or keep value conflicts, and set current values.

Covers: R-DISC2-005
"""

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


MATERIAL = "attribute|decision|case|material"
COLOURS = "attribute|decision|case|colours"
HEIGHT = "attribute|decision|case|height"
STARTED = "2026-12-20T10:00:00Z"
NOW = "2026-12-20T11:00:00Z"


@dataclasses.dataclass(eq=True)
class _LocalLedger:
    runs: list
    observations: list
    events: list


def _ledger_class():
    """The real fact-ledger Ledger when it can be found, else a same-shaped stand-in."""
    try:
        parents = Path(discrepancy_detector.__file__).resolve().parents
        gen = next((p for p in parents if p.name == "gen"), None)
        if gen is None:
            return _LocalLedger
        base = gen / "fact-ledger"
        flat = base / "fact_ledger.py"
        path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
        if not path.is_file():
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


def _run(source_id, content_hash):
    digest = "digest-" + source_id
    rid = _sha16("|".join([source_id, content_hash, "m", "p", "1", digest]))
    return {
        "run_id": rid,
        "kind": "extract",
        "source_id": source_id,
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": 1,
        "output_digest": digest,
        "started_at": STARTED,
    }


def _observation(run, attribute, value, start):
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
            "location": {"start": start, "end": start + 1},
            "quote": "q",
            "confidence": 0.9,
        },
    }
    oid = _sha16(
        run["run_id"] + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    )
    return {
        "observation_id": oid,
        "run_id": run["run_id"],
        "claim_key": "attribute|decision|case|" + attribute,
        "fact": fact,
        "message_id": None,
    }


def _ledger():
    r1 = _run("a", "ha")
    r2 = _run("b", "hb")
    observations = [
        _observation(r1, "material", "mostly plastic", 0),
        _observation(r2, "material", "plastic", 0),
        _observation(r1, "colours", "1", 10),
        _observation(r2, "colours", "yellow", 10),
        _observation(r1, "height", "10 cm", 20),
        _observation(r2, "height", "2.5 cm", 20),
    ]
    ledger_cls = _ledger_class()
    return ledger_cls(runs=[r1, r2], observations=observations, events=[])


def _claim(detection, key):
    matches = [c for c in field(detection, "claims") if field(c, "claim_key") == key]
    assert len(matches) == 1, matches
    return matches[0]


def _value_conflicts(detection):
    return [d for d in field(detection, "discrepancies") if field(d, "kind") == "value_conflict"]


def test_judgments_decide_value_conflicts_and_current_values(tmp_path):
    ledger = _ledger()
    current = {"a": "ha", "b": "hb"}
    repo_root = str(tmp_path)

    judgments = {
        MATERIAL: {"verdict": "same", "value": "Plastic"},
        COLOURS: {"verdict": "different", "value": None},
        HEIGHT: {"verdict": "conflict", "value": None},
    }
    detection = discrepancy_detector.detect(
        ledger, current, now=NOW, judgments=judgments, repo_root=repo_root
    )

    conflicts = _value_conflicts(detection)
    assert len(conflicts) == 1, conflicts
    assert field(conflicts[0], "claim_key") == HEIGHT
    assert list(field(conflicts[0], "values")) == ["10 cm", "2.5 cm"]

    assert field(_claim(detection, MATERIAL), "current_value") == "plastic"
    material_values = [
        field(v, "value") for v in field(detection, "values") if field(v, "claim_key") == MATERIAL
    ]
    assert material_values == ["mostly plastic", "plastic"]

    assert field(_claim(detection, COLOURS), "current_value") == "1"

    detection2 = discrepancy_detector.detect(
        ledger, current, now=NOW, judgments=None, repo_root=repo_root
    )
    conflicts2 = _value_conflicts(detection2)
    assert len(conflicts2) == 3, conflicts2
    assert sorted(field(d, "claim_key") for d in conflicts2) == sorted([MATERIAL, COLOURS, HEIGHT])
    assert field(_claim(detection2, MATERIAL), "current_value") == "mostly plastic"