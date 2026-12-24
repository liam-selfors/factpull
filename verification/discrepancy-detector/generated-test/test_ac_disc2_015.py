# hotdocs-criterion: sha256:718ed19c9d9230d7e99ea566e82269e7381be08629a674a651f66786ad03e5fd
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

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
    return next((p for p in here.parents if p.name == "gen"), None)


def _fact_ledger():
    try:
        candidates = []
        cwd_base = Path(".").resolve() / "gen" / "fact-ledger"
        candidates.append(cwd_base)
        gen = _gen_dir()
        if gen is not None:
            candidates.append(gen / "fact-ledger")
        for base in candidates:
            flat = base / "fact_ledger.py"
            path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
            if not path.is_file():
                continue
            existing = sys.modules.get("fact_ledger")
            if existing is not None and getattr(existing, "__file__", None):
                try:
                    if Path(existing.__file__).resolve() == path.resolve():
                        return existing
                except OSError:
                    pass
            return load_module(str(path), "fact_ledger")
    except Exception:
        return None
    return None


def _norm(t):
    return "" if t is None else " ".join(str(t).casefold().split())


def claim_key(fact):
    return "|".join(["attribute", fact["entity_type"], _norm(fact["entity_name"]), _norm(fact["attribute"])])


def make_fact(value, start):
    return {
        "kind": "attribute",
        "entity_type": "project",
        "entity_name": "Alpha",
        "attribute": "cost",
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": "box.mbox",
            "location": {"start": start},
            "quote": "q",
            "confidence": 0.9,
        },
    }


def make_ledger():
    run = {
        "run_id": "r1",
        "kind": "extract",
        "source_id": "box.mbox",
        "content_hash": "h1",
        "model": "m",
        "prompt_version": "p",
        "pass_no": 1,
        "output_digest": "d1",
        "started_at": "2026-12-20T10:00:00Z",
    }
    f1 = make_fact("2000", 100)
    f2 = make_fact("1000", 900)
    observations = [
        {"observation_id": "o1", "run_id": "r1", "claim_key": claim_key(f1), "fact": f1, "message_id": "a"},
        {"observation_id": "o2", "run_id": "r1", "claim_key": claim_key(f2), "fact": f2, "message_id": "b"},
    ]
    fl = _fact_ledger()
    if fl is not None and hasattr(fl, "Ledger"):
        try:
            return fl.Ledger(runs=[run], observations=observations, events=[])
        except Exception:
            pass
    return SimpleNamespace(runs=[run], observations=observations, events=[])


KEY = claim_key(make_fact("2000", 100))


def run_detect(said):
    return discrepancy_detector.detect(
        make_ledger(),
        {"box.mbox": "h1"},
        now="2026-12-20T11:00:00Z",
        said=said,
    )


def get_claim(det):
    claims = [c for c in field(det, "claims") if field(c, "claim_key") == KEY]
    assert len(claims) == 1
    return claims[0]


def test_said_time_orders_before_position():
    det = run_detect({"box.mbox": {
        "a": ["2024-03-04T10:00:00Z", "time"],
        "b": ["2024-01-15T09:00:00Z", "time"],
    }})
    assert field(get_claim(det), "current_value") == "2000"
    found = [
        d for d in field(det, "discrepancies")
        if field(d, "claim_key") == KEY and field(d, "kind") == "superseded"
    ]
    assert len(found) == 1
    assert field(found[0], "status") == "accepted"
    assert list(field(found[0], "values")) == ["1000", "2000"]


def test_same_time_later_position_counts():
    det = run_detect({"box.mbox": {
        "a": ["2024-03-04T10:00:00Z", "time"],
        "b": ["2024-03-04T10:00:00Z", "time"],
    }})
    assert field(get_claim(det), "current_value") == "1000"


def test_without_said_later_position_counts():
    det = run_detect(None)
    assert field(get_claim(det), "current_value") == "1000"