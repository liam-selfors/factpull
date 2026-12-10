# hotdocs-criterion: sha256:25d1f25348c4ff14f150579eb0ed09b301ca1c15a39f3303c13f01230ac88392
import importlib.util
import sys
from pathlib import Path

import claim_matcher


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tool_fact_ledger():
    gen = next(p for p in Path(claim_matcher.__file__).resolve().parents if p.name == "gen")
    base = gen / "fact-ledger"
    flat = base / "fact_ledger.py"
    path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fact_ledger")


def test_canonicalize_falls_back_to_tool_root_fact_ledger(tmp_path):
    r = tmp_path / "r"
    r.mkdir()
    assert not (r / "gen").exists()
    assert list(r.iterdir()) == []

    fact_ledger = _tool_fact_ledger()
    Ledger = fact_ledger.Ledger

    run = {
        "run_id": "run1",
        "kind": "extract",
        "source_id": "s",
        "content_hash": "h",
        "model": "m",
        "prompt_version": "v1",
        "pass_no": 1,
        "output_digest": "d",
        "started_at": "2026-01-01T00:00:00Z",
    }
    fact = {
        "kind": "entity",
        "entity_type": "person",
        "entity_name": "Ann",
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": "s",
            "location": {"start": 0, "end": 3},
            "quote": "Ann",
            "confidence": 0.9,
        },
    }
    observation = {
        "observation_id": "obs1",
        "run_id": "run1",
        "claim_key": "entity|person|ann",
        "fact": fact,
        "message_id": None,
    }
    ledger = Ledger(runs=[run], observations=[observation], events=[])

    result = claim_matcher.canonicalize(ledger, {"s": "h"}, model=None, repo_root=str(r))

    assert isinstance(result, Ledger)
    observations = field(result, "observations")
    assert len(observations) == 1
    obs = observations[0]
    assert field(obs, "claim_key") == "entity|person|ann"
    assert field(obs, "entity_key") == "entity|person|ann"