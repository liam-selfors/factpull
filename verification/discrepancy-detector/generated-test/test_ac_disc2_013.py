# hotdocs-criterion: sha256:7369441101064fdbdf4fc264f6c662e6728e5ed2add790ba50f76382035548e0
import hashlib
import json
from dataclasses import dataclass, field as dc_field

import discrepancy_detector


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@dataclass(eq=True)
class Ledger:
    runs: list = dc_field(default_factory=list)
    observations: list = dc_field(default_factory=list)
    events: list = dc_field(default_factory=list)


STARTED = "2026-12-20T10:00:00Z"
NOW = "2026-12-20T11:00:00Z"

MATERIAL = "attribute|decision|case|material"
COLOURS = "attribute|decision|case|colours"
HEIGHT = "attribute|decision|case|height"


def _normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def _claim_key(fact):
    return "|".join(
        [
            "attribute",
            fact["entity_type"],
            _normalize(fact["entity_name"]),
            _normalize(fact["attribute"]),
        ]
    )


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    return _sha16("|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest]))


def _observation_id(run_id, fact):
    return _sha16(
        run_id + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    )


def _run(source_id, content_hash):
    digest = "digest-" + source_id
    rid = _run_id(source_id, content_hash, "m", "p", 1, digest)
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
    return Ledger(runs=[r1, r2], observations=observations, events=[])


def _claim(detection, key):
    matches = [c for c in field(detection, "claims") if field(c, "claim_key") == key]
    assert len(matches) == 1, matches
    return matches[0]


def _value_conflicts(detection):
    return [d for d in field(detection, "discrepancies") if field(d, "kind") == "value_conflict"]


def test_ac_disc2_013_judgments_and_standing_values(tmp_path):
    ledger = _ledger()
    current = {"a": "ha", "b": "hb"}
    repo_root = str(tmp_path)

    assert ledger.observations[0]["claim_key"] == MATERIAL
    assert ledger.observations[2]["claim_key"] == COLOURS
    assert ledger.observations[4]["claim_key"] == HEIGHT

    judgments = {
        MATERIAL: {"verdict": "same", "value": "Plastic"},
        COLOURS: {"verdict": "different", "value": None},
        HEIGHT: {"verdict": "conflict", "value": None},
    }
    detection = discrepancy_detector.detect(
        ledger, current, now=NOW, judgments=judgments, repo_root=repo_root
    )

    conflicts = _value_conflicts(detection)
    assert len(conflicts) == 1
    assert field(conflicts[0], "claim_key") == HEIGHT
    assert list(field(conflicts[0], "values")) == ["10 cm", "2.5 cm"]

    assert field(_claim(detection, MATERIAL), "current_value") == "plastic"
    material_values = [
        field(v, "value") for v in field(detection, "values") if field(v, "claim_key") == MATERIAL
    ]
    assert sorted(material_values) == ["mostly plastic", "plastic"]

    assert field(_claim(detection, COLOURS), "current_value") == "1"

    detection2 = discrepancy_detector.detect(
        ledger, current, now=NOW, judgments=None, repo_root=repo_root
    )
    conflicts2 = _value_conflicts(detection2)
    assert len(conflicts2) == 3
    assert sorted(field(d, "claim_key") for d in conflicts2) == sorted([MATERIAL, COLOURS, HEIGHT])
    assert field(_claim(detection2, MATERIAL), "current_value") == "mostly plastic"