# hotdocs-criterion: sha256:1e103d800a54986292afd5e94c3cbeed405bad98e7ae6d436fcc245127034371
import dataclasses
import importlib.util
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


@dataclasses.dataclass(eq=True)
class _FallbackLedger:
    runs: list
    observations: list
    events: list


def _ledger_class():
    try:
        here = Path(discrepancy_detector.__file__).resolve()
        gen = None
        for p in here.parents:
            if p.name == "gen":
                gen = p
                break
        candidates = []
        local = Path(os.getcwd()) / "gen" / "fact-ledger"
        candidates.append(local)
        if gen is not None:
            candidates.append(gen / "fact-ledger")
        for base in candidates:
            flat = base / "fact_ledger.py"
            pkg = base / "fact_ledger" / "__init__.py"
            path = flat if flat.is_file() else (pkg if pkg.is_file() else None)
            if path is None:
                continue
            existing = sys.modules.get("fact_ledger")
            if existing is not None and getattr(existing, "__file__", None):
                if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
                    return existing.Ledger
            return load_module(str(path), "fact_ledger").Ledger
    except Exception:
        pass
    return _FallbackLedger


STARTED = "2026-12-20T10:00:00Z"
NOW = "2026-12-20T11:00:00Z"

# claim_key per fact-ledger: attribute|<entity type>|<normalized name>|<normalized attribute>
KEY = "attribute|project|project alpha|cost"


def _fact(value, source_id):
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
        "evidence": {
            "source_id": source_id,
            "location": {"start": 0, "end": 1},
            "quote": "q",
            "confidence": 0.9,
        },
    }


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


def _obs(obs_id, run_id, source_id, value, message_id):
    return {
        "observation_id": obs_id,
        "run_id": run_id,
        "claim_key": KEY,
        "fact": _fact(value, source_id),
        "message_id": message_id,
    }


def _ledger(with_notes=False):
    runs = [_run("r1", "march.eml", "h1"), _run("r2", "january.eml", "h2")]
    observations = [
        _obs("o1", "r1", "march.eml", "2000", "m1"),
        _obs("o2", "r2", "january.eml", "1000", "j1"),
    ]
    if with_notes:
        runs.append(_run("r3", "notes.txt", "h3"))
        observations.append(_obs("o3", "r3", "notes.txt", "1500", None))
    Ledger = _ledger_class()
    return Ledger(runs=runs, observations=observations, events=[])


def _current(with_notes=False):
    current = {"march.eml": "h1", "january.eml": "h2"}
    if with_notes:
        current["notes.txt"] = "h3"
    return current


SAID = {
    "march.eml": {"m1": ["2024-03-04T10:00:00Z", "time", "pA"]},
    "january.eml": {"j1": ["2024-01-15T09:00:00Z", "time", "pA"]},
}


def _detect(said, with_notes=False):
    return discrepancy_detector.detect(
        _ledger(with_notes), _current(with_notes), now=NOW, said=said
    )


def _claim(detection):
    matches = [c for c in field(detection, "claims") if field(c, "claim_key") == KEY]
    assert len(matches) == 1
    return matches[0]


def _discs(detection, kind=None):
    out = [d for d in field(detection, "discrepancies") if field(d, "claim_key") == KEY]
    if kind is not None:
        out = [d for d in out if field(d, "kind") == kind]
    return out


def _all_kinds(detection):
    return [field(d, "kind") for d in field(detection, "discrepancies")]


def test_same_speaker_later_value_is_a_change():
    detection = _detect(SAID)
    assert field(_claim(detection), "current_value") == "2000"
    assert "value_conflict" not in _all_kinds(detection)
    sup = _discs(detection, "superseded")
    assert len(sup) == 1
    d = sup[0]
    assert field(d, "status") == "accepted"
    assert list(field(d, "values")) == ["1000", "2000"]
    assert field(d, "suggested_check") == (
        "pA gave 2000 on 2024-03-04, after 1000 on 2024-01-15. "
        "Confirm the earlier value no longer holds."
    )


def test_without_said_runs_tie_and_conflict():
    detection = _detect(None)
    assert field(_claim(detection), "current_value") == "1000"
    vc = _discs(detection, "value_conflict")
    assert len(vc) == 1
    assert field(vc[0], "status") == "open"
    assert list(field(vc[0], "values")) == ["1000", "2000"]


def test_undated_statement_never_replaces_dated_one():
    detection = _detect(SAID, with_notes=True)
    assert field(_claim(detection), "current_value") == "2000"
    vc = _discs(detection, "value_conflict")
    assert len(vc) == 1
    d = vc[0]
    assert field(d, "status") == "open"
    assert list(field(d, "values")) == ["1000", "1500", "2000"]
    assert field(d, "suggested_check") == (
        "Values differ: 1000 / 1500 / 2000. Check the quoted evidence and resolve to one value."
        " (notes.txt has no date)"
    )


def test_same_month_is_same_time():
    said = {
        "march.eml": {"m1": ["2024-03-04T10:00:00Z", "time", "pA"]},
        "january.eml": {"j1": ["2024-03-01T00:00:00Z", "month", "pA"]},
    }
    detection = _detect(said)
    vc = _discs(detection, "value_conflict")
    assert len(vc) == 1
    assert field(vc[0], "status") == "open"
    assert list(field(vc[0], "values")) == ["1000", "2000"]
    assert field(_claim(detection), "current_value") == "1000"


def test_same_minute_is_same_time():
    said = {
        "march.eml": {"m1": ["2024-03-04T10:00:59Z", "time", "pA"]},
        "january.eml": {"j1": ["2024-03-04T10:00:01Z", "time", "pA"]},
    }
    detection = _detect(said)
    vc = _discs(detection, "value_conflict")
    assert len(vc) == 1
    assert field(vc[0], "status") == "open"


def test_next_minute_is_later():
    said = {
        "march.eml": {"m1": ["2024-03-04T10:01:00Z", "time", "pA"]},
        "january.eml": {"j1": ["2024-03-04T10:00:59Z", "time", "pA"]},
    }
    detection = _detect(said)
    assert "value_conflict" not in _all_kinds(detection)
    assert field(_claim(detection), "current_value") == "2000"