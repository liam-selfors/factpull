# hotdocs-criterion: sha256:e27ab37cf7b53611d943ae70f5f687b0dff14c42824f7915818f0e7dcac5b0ff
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


STARTED = "2026-12-20T10:00:00Z"
NOW = "2026-12-20T11:00:00Z"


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
    return _sha16(
        "|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest])
    )


def _observation_id(run_id, fact):
    return _sha16(
        run_id + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    )


@dataclasses.dataclass(eq=True)
class _FallbackLedger:
    runs: list
    observations: list
    events: list


def _find_fact_ledger_path():
    try:
        here = Path(discrepancy_detector.__file__).resolve()
    except Exception:
        return None
    for parent in here.parents:
        if parent.name == "gen":
            base = parent / "fact-ledger"
            flat = base / "fact_ledger.py"
            if flat.is_file():
                return flat
            pkg = base / "fact_ledger" / "__init__.py"
            if pkg.is_file():
                return pkg
    return None


def _ledger_class():
    path = _find_fact_ledger_path()
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        if path is None or Path(existing.__file__).resolve() == path.resolve():
            cls = getattr(existing, "Ledger", None)
            if cls is not None:
                return cls
    if path is not None:
        try:
            module = load_module(str(path), "fact_ledger")
            cls = getattr(module, "Ledger", None)
            if cls is not None:
                return cls
        except Exception:
            pass
    return _FallbackLedger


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


def _obs(run, message_id, value):
    fact = {
        "kind": "attribute",
        "entity_type": "organization",
        "entity_name": "Acme",
        "attribute": "revenue",
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": run["source_id"],
            "location": {"start": 0, "end": 1},
            "quote": "q",
            "confidence": 0.9,
        },
    }
    return {
        "observation_id": _observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": _claim_key(fact),
        "fact": fact,
        "message_id": message_id,
    }


def _ledger(with_third=False):
    r1 = _run("pm.eml", "h1")
    r2 = _run("ceo.eml", "h2")
    runs = [r1, r2]
    obs = [_obs(r1, "m1", "8m"), _obs(r2, "c1", "50m")]
    if with_third:
        r3 = _run("ceo2.eml", "h3")
        runs.append(r3)
        obs.append(_obs(r3, "c2", "8m"))
    cls = _ledger_class()
    return cls(runs=runs, observations=obs, events=[]), obs[0]["claim_key"]


def _detect(ledger, current, said):
    return discrepancy_detector.detect(ledger, current, now=NOW, said=said)


def _claim(det, ck):
    matches = [c for c in field(det, "claims") if field(c, "claim_key") == ck]
    assert len(matches) == 1
    return matches[0]


def _discs(det, ck):
    return [d for d in field(det, "discrepancies") if field(d, "claim_key") == ck]


def _kinds(det, ck):
    return [(field(d, "kind"), field(d, "status")) for d in _discs(det, ck)]


CURRENT = {"pm.eml": "h1", "ceo.eml": "h2"}
FIRST_SAID = {
    "pm.eml": {"m1": ["2024-03-09T10:00:00Z", "time", "pB"]},
    "ceo.eml": {"c1": ["2024-03-02T10:00:00Z", "time", "pA"]},
}


def test_different_speakers_conflict():
    ledger, ck = _ledger()
    det = _detect(ledger, CURRENT, FIRST_SAID)
    assert field(_claim(det, ck), "current_value") == "8m"
    assert all(field(d, "kind") != "superseded" for d in field(det, "discrepancies"))
    vc = [d for d in _discs(det, ck) if field(d, "kind") == "value_conflict"]
    assert len(vc) == 1
    assert field(vc[0], "status") == "open"
    assert list(field(vc[0], "values")) == ["50m", "8m"]
    assert field(vc[0], "suggested_check") == (
        "Different speakers give different values: 8m (pm.eml, 2024-03-09) and "
        "50m (ceo.eml, 2024-03-02). Showing the newest. It may have changed, "
        "one may be wrong, or they may be about different things."
    )


def test_same_speaker_is_a_change():
    ledger, ck = _ledger()
    said = {
        "pm.eml": {"m1": ["2024-03-09T10:00:00Z", "time", "pA"]},
        "ceo.eml": {"c1": ["2024-03-02T10:00:00Z", "time", "pA"]},
    }
    det = _detect(ledger, CURRENT, said)
    kinds = _kinds(det, ck)
    assert ("superseded", "accepted") in kinds
    assert all(k != "value_conflict" for k, _ in kinds)
    assert field(_claim(det, ck), "current_value") == "8m"


def test_no_speaker_is_never_a_change():
    ledger, ck = _ledger()
    said = {
        "pm.eml": {"m1": ["2024-03-09T10:00:00Z", "time"]},
        "ceo.eml": {"c1": ["2024-03-02T10:00:00Z", "time", "pA"]},
    }
    det = _detect(ledger, CURRENT, said)
    assert ("value_conflict", "open") in _kinds(det, ck)


def test_both_speakers_none():
    ledger, ck = _ledger()
    said = {
        "pm.eml": {"m1": ["2024-03-09T10:00:00Z", "time", None]},
        "ceo.eml": {"c1": ["2024-03-02T10:00:00Z", "time", None]},
    }
    det = _detect(ledger, CURRENT, said)
    assert ("value_conflict", "open") in _kinds(det, ck)
    assert field(_claim(det, ck), "current_value") == "8m"


def test_speaker_later_agrees_with_newest():
    ledger, ck = _ledger(with_third=True)
    current = dict(CURRENT)
    current["ceo2.eml"] = "h3"
    said = dict(FIRST_SAID)
    said["ceo2.eml"] = {"c2": ["2024-03-12T10:00:00Z", "time", "pA"]}
    det = _detect(ledger, current, said)
    assert all(field(d, "kind") != "value_conflict" for d in field(det, "discrepancies"))
    assert ("superseded", "accepted") in _kinds(det, ck)
    assert field(_claim(det, ck), "current_value") == "8m"