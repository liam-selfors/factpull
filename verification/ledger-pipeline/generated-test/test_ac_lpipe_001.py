# hotdocs-criterion: sha256:9a621c688bb270b001faa17f54f3234466fe5b3b2c1286011876b4be56d45522
import hashlib
import json

import ledger_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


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


def _read_jsonl(path):
    if not path.exists():
        return []
    out = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                out.append(json.loads(line))
    return out


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _expected_digest(facts):
    return _sha16(json.dumps(facts, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


def _fact_ledger_run_id(source_id, content_hash, model, prompt_version, pass_no, digest):
    return _sha16("|".join([source_id, content_hash, model, prompt_version, str(pass_no), digest]))


def test_ac_lpipe_001(tmp_path):
    d = tmp_path
    led = d / "led"

    fy = _fact("risk", "Yellow")
    fs = _fact("decision", "Ship Friday")
    fs2 = _fact("decision", "ship friday")

    x1 = {"source_id": "s", "pass_no": 1, "prompt_version": "p", "facts": [[fy, "m1"], [fs, None]]}
    x2 = {"source_id": "s", "pass_no": 2, "prompt_version": "p", "facts": [[fs2, "m2"]]}

    # First build
    build = ledger_pipeline.record_and_detect(
        [x1, x2], {"s": "h"}, ledger_dir=str(led), model_name="m", now="2026-12-09T11:00:00Z"
    )
    assert field(build, "runs_added") == 2
    assert field(build, "observations_added") == 3
    assert field(build, "open") == 1
    assert field(build, "accepted") == 0
    assert field(build, "resolved") == 0
    assert dict(field(build, "open_by_kind")) == {"unstable": 1}

    runs = _read_jsonl(led / "runs.jsonl")
    assert len(runs) == 2
    digest1 = _expected_digest([[fy, "m1"], [fs, None]])
    expected_run_id = _fact_ledger_run_id("s", "h", "m", "p", 1, digest1)
    first = runs[0]
    assert first["run_id"] == expected_run_id
    assert first["output_digest"] == digest1
    assert first["content_hash"] == "h"
    assert first["model"] == "m"
    assert first["started_at"] == "2026-12-09T11:00:00Z"

    observations = _read_jsonl(led / "observations.jsonl")
    assert len(observations) == 3
    assert observations[0]["claim_key"] == "entity|risk|yellow"
    assert observations[0]["message_id"] == "m1"

    events = _read_jsonl(led / "audit.jsonl")
    assert len(events) == 1
    assert events[0]["action"] == "opened"
    assert events[0]["actor"] == "rule:detector"

    model = field(build, "model")
    entity_types = field(model, "entity_types")
    assert field(entity_types[0], "name") == "extraction_run"

    batches = field(build, "batches")
    open_batches = [b for b in batches if field(b, "entity") == "open_discrepancy"]
    assert len(open_batches) == 1
    ob = open_batches[0]
    rows = field(ob, "rows")
    assert len(rows) == 1
    columns = list(field(ob, "columns"))
    assert rows[0][columns.index("entity_name")] == "Yellow"

    # Second build, same arguments but a later time
    build2 = ledger_pipeline.record_and_detect(
        [x1, x2], {"s": "h"}, ledger_dir=str(led), model_name="m", now="2026-12-09T12:00:00Z"
    )
    assert field(build2, "runs_added") == 0
    assert field(build2, "observations_added") == 0
    assert field(build2, "open") == 1
    assert len(_read_jsonl(led / "audit.jsonl")) == 1

    # Third build: no extractions, no current sources
    build3 = ledger_pipeline.record_and_detect(
        [], {}, ledger_dir=str(led), model_name=None, now="2026-12-09T13:00:00Z"
    )
    assert field(build3, "open") == 0
    assert dict(field(build3, "open_by_kind")) == {}
    events3 = _read_jsonl(led / "audit.jsonl")
    assert events3[-1]["action"] == "closed"
    assert events3[-1]["at"] == "2026-12-09T13:00:00Z"


def test_output_digest():
    assert ledger_pipeline.output_digest([]) == hashlib.sha256(b"[]").hexdigest()[:16]
    assert ledger_pipeline.output_digest([["Zoë", None]]) == "4c0f3eb357951a17"