# hotdocs-criterion: sha256:e684fdf3e62f07305e41c1a572e68c9706a85c72724bb64ca26592d591f261d7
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


def _gen_dir():
    try:
        for p in Path(discrepancy_detector.__file__).resolve().parents:
            if p.name == "gen":
                return p
    except Exception:
        return None
    return None


@dataclasses.dataclass(eq=True)
class _LocalLedger:
    runs: list
    observations: list
    events: list


def _ledger_class():
    gen = _gen_dir()
    if gen is None:
        return _LocalLedger
    base = gen / "fact-ledger"
    flat = base / "fact_ledger.py"
    path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
    if not path.is_file():
        return _LocalLedger
    try:
        existing = sys.modules.get("fact_ledger")
        if existing is not None and getattr(existing, "__file__", None):
            if Path(existing.__file__).resolve() == path.resolve():
                return existing.Ledger
        return load_module(str(path), "fact_ledger").Ledger
    except Exception:
        return _LocalLedger


def _h16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


STARTED = "2026-12-20T10:00:00Z"
NOW = "2026-12-20T11:00:00Z"
CLAIM_KEY = "attribute|project|project alpha|cost"


def _fact(source_id, value):
    return {
        "kind": "attribute",
        "entity_type": "project",
        "entity_name": "Project Alpha",
        "attribute": "cost",
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {"source_id": source_id, "location": None, "quote": "q", "confidence": 0.9},
    }


def _run(source_id, content_hash):
    digest = "d-" + source_id
    rid = _h16("|".join([source_id, content_hash, "m", "p", "1", digest]))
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


def _obs(run, value, message_id):
    fact = _fact(run["source_id"], value)
    oid = _h16(run["run_id"] + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False))
    return {
        "observation_id": oid,
        "run_id": run["run_id"],
        "claim_key": CLAIM_KEY,
        "fact": fact,
        "message_id": message_id,
    }


def _ledger(with_notes=False):
    r1 = _run("march.eml", "h1")
    r2 = _run("january.eml", "h2")
    runs = [r1, r2]
    observations = [_obs(r1, "2000", "m1"), _obs(r2, "1000", "j1")]
    if with_notes:
        r3 = _run("notes.txt", "h3")
        runs.append(r3)
        observations.append(_obs(r3, "1500", None))
    return _ledger_class()(runs=runs, observations=observations, events=[])


def _current(with_notes=False):
    cur = {"march.eml": "h1", "january.eml": "h2"}
    if with_notes:
        cur["notes.txt"] = "h3"
    return cur


SAID = {
    "march.eml": {"m1": ["2024-03-04T10:00:00Z", "time", "pA"]},
    "january.eml": {"j1": ["2024-01-15T09:00:00Z", "time", "pA"]},
}


def _detect(said, with_notes=False):
    kwargs = {"now": NOW, "said": said}
    gen = _gen_dir()
    if gen is not None:
        kwargs["repo_root"] = str(gen.parent)
    return discrepancy_detector.detect(_ledger(with_notes), _current(with_notes), **kwargs)


def _claim(detection):
    claims = [c for c in field(detection, "claims") if field(c, "claim_key") == CLAIM_KEY]
    assert len(claims) == 1
    return claims[0]


def _discs(detection, kind):
    return [
        d for d in field(detection, "discrepancies")
        if field(d, "kind") == kind and field(d, "claim_key") == CLAIM_KEY
    ]


def _no_value_conflict(detection):
    assert not [d for d in field(detection, "discrepancies") if field(d, "kind") == "value_conflict"]


def test_dated_same_speaker_change_is_superseded():
    det = _detect(SAID)
    assert field(_claim(det), "current_value") == "2000"
    _no_value_conflict(det)
    sup = _discs(det, "superseded")
    assert len(sup) == 1
    d = sup[0]
    assert field(d, "status") == "accepted"
    assert list(field(d, "values")) == ["1000", "2000"]
    assert field(d, "suggested_check") == (
        "cost changed to 2000 on 2024-03-04; earlier 1000 on 2024-01-15. "
        "Confirm the earlier value no longer holds."
    )


def test_without_said_is_value_conflict():
    det = _detect(None)
    assert field(_claim(det), "current_value") == "1000"
    vc = _discs(det, "value_conflict")
    assert len(vc) == 1
    assert field(vc[0], "status") == "open"
    assert list(field(vc[0], "values")) == ["1000", "2000"]


def test_undated_third_source_never_replaces_dated():
    det = _detect(SAID, with_notes=True)
    assert field(_claim(det), "current_value") == "2000"
    vc = _discs(det, "value_conflict")
    assert len(vc) == 1
    d = vc[0]
    assert field(d, "status") == "open"
    assert list(field(d, "values")) == ["1000", "1500", "2000"]
    assert field(d, "suggested_check") == (
        "Values differ: 1000 / 1500 / 2000. Check the quoted evidence and resolve to one value. "
        "(notes.txt has no date)"
    )


def test_same_month_is_same_time():
    said = {
        "march.eml": {"m1": ["2024-03-04T10:00:00Z", "time", "pA"]},
        "january.eml": {"j1": ["2024-03-01T00:00:00Z", "month", "pA"]},
    }
    det = _detect(said)
    vc = _discs(det, "value_conflict")
    assert len(vc) == 1
    assert field(vc[0], "status") == "open"
    assert list(field(vc[0], "values")) == ["1000", "2000"]
    assert field(_claim(det), "current_value") == "1000"


def test_same_minute_is_same_time():
    said = {
        "march.eml": {"m1": ["2024-03-04T10:00:59Z", "time", "pA"]},
        "january.eml": {"j1": ["2024-03-04T10:00:01Z", "time", "pA"]},
    }
    det = _detect(said)
    vc = _discs(det, "value_conflict")
    assert len(vc) == 1
    assert field(vc[0], "status") == "open"


def test_next_minute_is_later():
    said = {
        "march.eml": {"m1": ["2024-03-04T10:01:00Z", "time", "pA"]},
        "january.eml": {"j1": ["2024-03-04T10:00:59Z", "time", "pA"]},
    }
    det = _detect(said)
    _no_value_conflict(det)
    assert field(_claim(det), "current_value") == "2000"