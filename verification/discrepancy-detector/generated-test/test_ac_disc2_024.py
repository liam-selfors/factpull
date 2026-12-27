# hotdocs-criterion: sha256:7848742b3a2ee22a4922d19763a25c6ed3363d93f961863b2e1d33632269a3e3
"""AC-DISC2-024: one correction_conflict per dispute whose claim is a claim of this detection."""

import dataclasses
import hashlib
import importlib.util
import json
import os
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


def _gen_dir():
    try:
        here = Path(discrepancy_detector.__file__).resolve()
    except Exception:
        return None
    for p in here.parents:
        if p.name == "gen":
            return p
    return None


def _fact_ledger():
    gen = _gen_dir()
    if gen is None:
        return None
    base = gen / "fact-ledger"
    if (base / "fact_ledger.py").is_file():
        path = base / "fact_ledger.py"
    elif (base / "fact_ledger" / "__init__.py").is_file():
        path = base / "fact_ledger" / "__init__.py"
    else:
        return None
    existing = sys.modules.get("fact_ledger")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    try:
        return load_module(str(path), "fact_ledger")
    except Exception:
        return None


@dataclasses.dataclass(eq=True)
class _LocalLedger:
    runs: list
    observations: list
    events: list


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    return _sha16("|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest]))


def _observation_id(rid, fact):
    return _sha16(rid + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


def _claim_key(fact):
    def norm(t):
        return "" if t is None else " ".join(str(t).casefold().split())
    return "|".join(["attribute", fact["entity_type"], norm(fact["entity_name"]), norm(fact["attribute"])])


STARTED = "2026-12-20T10:00:00Z"
NOW = "2026-12-20T11:00:00Z"
BROOK_KEY = "attribute|contract|brook|value"


def _run(source_id, content_hash):
    rid = _run_id(source_id, content_hash, "m", "p", 1, "digest-" + source_id)
    return {
        "run_id": rid,
        "kind": "extraction",
        "source_id": source_id,
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": 1,
        "output_digest": "digest-" + source_id,
        "started_at": STARTED,
    }


def _fact(source_id, name, value):
    return {
        "kind": "attribute",
        "entity_type": "contract",
        "entity_name": name,
        "attribute": "value",
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": source_id,
            "location": {"start": 0, "end": 1},
            "quote": "q",
            "confidence": 0.9,
        },
    }


def _observation(run, message_id, fact):
    return {
        "observation_id": _observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": _claim_key(fact),
        "fact": fact,
        "message_id": message_id,
    }


def _build():
    ra = _run("a.eml", "ha")
    rb = _run("b.eml", "hb")
    oa = _observation(ra, "m1", _fact("a.eml", "Alder", "1000"))
    ob = _observation(rb, "m2", _fact("b.eml", "Brook", "500"))
    fl = _fact_ledger()
    ledger_cls = getattr(fl, "Ledger", None) if fl is not None else None
    if ledger_cls is None:
        ledger_cls = _LocalLedger
    ledger = ledger_cls(runs=[ra, rb], observations=[oa, ob], events=[])
    return ledger, oa, ob


def _disputes():
    return [
        {
            "claim_key": BROOK_KEY,
            "source_id": "b.eml",
            "corrections": [
                {"correction_id": "x1", "actor": "person:ann", "at": "2026-04-20T09:00:00Z",
                 "note": "invoice", "value": "50"},
                {"correction_id": "x2", "actor": "person:bo", "at": "2026-04-22T09:00:00Z",
                 "note": "memo", "value": None},
            ],
        }
    ]


def _detect(ledger, current):
    gen = _gen_dir()
    kwargs = {"now": NOW, "disputes": _disputes()}
    if gen is not None:
        kwargs["repo_root"] = str(gen.parent)
    return discrepancy_detector.detect(ledger, current, **kwargs)


def test_ac_disc2_024_one_correction_conflict_per_dispute():
    ledger, oa, ob = _build()
    assert ob["claim_key"] == BROOK_KEY

    detection = _detect(ledger, {"a.eml": "ha", "b.eml": "hb"})
    conflicts = [d for d in field(detection, "discrepancies") if field(d, "kind") == "correction_conflict"]
    assert len(conflicts) == 1
    c = conflicts[0]
    assert field(c, "claim_key") == BROOK_KEY
    assert list(field(c, "values")) == ["50", "not a fact"]
    assert list(field(c, "observation_ids")) == [ob["observation_id"]]


def test_ac_disc2_024_no_correction_conflict_when_claim_not_detected():
    ledger, oa, ob = _build()

    detection = _detect(ledger, {"a.eml": "ha"})
    conflicts = [d for d in field(detection, "discrepancies") if field(d, "kind") == "correction_conflict"]
    assert conflicts == []
    assert list(field(detection, "new_events")) == []