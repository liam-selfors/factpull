# hotdocs-criterion: sha256:42d9d3ccba03666bb9bdaccc437aeb902ada665356200532a8e5666b177ffbd1
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import ledger_pipeline


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _load_fact_ledger():
    gen = next(p for p in Path(ledger_pipeline.__file__).resolve().parents if p.name == "gen")
    base = gen / "fact-ledger"
    path = base / "fact_ledger.py"
    if not path.is_file():
        path = base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fact_ledger")


def _fact(entity_type, entity_name):
    return {
        "kind": "entity",
        "entity_type": entity_type,
        "entity_name": entity_name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": "s",
            "location": {"start": 0, "end": 1},
            "quote": "q",
            "confidence": 0.9,
        },
    }


def _digest(facts):
    text = json.dumps(facts, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _lines(path):
    out = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                out.append(json.loads(line))
    return out


def test_ac_lpipe_001(tmp_path, monkeypatch):
    d = tmp_path / "d"
    d.mkdir()
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    monkeypatch.chdir(cwd)

    fy = _fact("risk", "Yellow")
    fs = _fact("decision", "Ship Friday")
    fs2 = _fact("decision", "ship friday")
    x1 = {"source_id": "s", "pass_no": 1, "prompt_version": "p", "facts": [[fy, "m1"], [fs, None]]}
    x2 = {"source_id": "s", "pass_no": 2, "prompt_version": "p", "facts": [[fs2, "m2"]]}
    led = d / "led"

    build = ledger_pipeline.record_and_detect(
        [x1, x2], {"s": "h"}, ledger_dir=str(led), model_name="m", now="2026-12-09T11:00:00Z"
    )
    assert field(build, "runs_added") == 2
    assert field(build, "observations_added") == 3
    assert field(build, "open") == 1
    assert field(build, "accepted") == 0
    assert field(build, "resolved") == 0
    assert dict(field(build, "open_by_kind")) == {"unstable": 1}

    fl = _load_fact_ledger()
    digest1 = _digest([[fy, "m1"], [fs, None]])
    expected_run_id = fl.run_id("s", "h", "m", "p", 1, digest1)

    runs = _lines(led / "runs.jsonl")
    assert len(runs) == 2
    first = runs[0]
    assert first["run_id"] == expected_run_id
    assert first["output_digest"] == digest1
    assert first["content_hash"] == "h"
    assert first["model"] == "m"
    assert first["started_at"] == "2026-12-09T11:00:00Z"

    observations = _lines(led / "observations.jsonl")
    assert len(observations) == 3
    assert observations[0]["claim_key"] == "entity|risk|yellow"
    assert observations[0]["message_id"] == "m1"

    events = _lines(led / "audit.jsonl")
    assert len(events) == 1
    assert events[0]["action"] == "opened"
    assert events[0]["actor"] == "rule:detector"

    model = field(build, "model")
    entity_types = list(field(model, "entity_types"))
    assert field(entity_types[0], "name") == "extraction_run"

    batches = [b for b in field(build, "batches") if field(b, "entity") == "open_discrepancy"]
    assert len(batches) == 1
    batch = batches[0]
    rows = list(field(batch, "rows"))
    assert len(rows) == 1
    columns = list(field(batch, "columns"))
    assert rows[0][columns.index("entity_name")] == "Yellow"

    # Second call: same arguments, later time.
    build2 = ledger_pipeline.record_and_detect(
        [x1, x2], {"s": "h"}, ledger_dir=str(led), model_name="m", now="2026-12-09T12:00:00Z"
    )
    assert field(build2, "runs_added") == 0
    assert field(build2, "observations_added") == 0
    assert field(build2, "open") == 1
    assert len(_lines(led / "audit.jsonl")) == 1

    # Third call: no extractions, no current sources.
    build3 = ledger_pipeline.record_and_detect(
        [], {}, ledger_dir=str(led), model_name=None, now="2026-12-09T13:00:00Z"
    )
    assert field(build3, "open") == 0
    assert dict(field(build3, "open_by_kind")) == {}
    events3 = _lines(led / "audit.jsonl")
    assert events3[-1]["action"] == "closed"
    assert events3[-1]["at"] == "2026-12-09T13:00:00Z"

    # output_digest
    assert ledger_pipeline.output_digest([]) == hashlib.sha256(b"[]").hexdigest()[:16]
    assert ledger_pipeline.output_digest([["Zoë", None]]) == "4c0f3eb357951a17"