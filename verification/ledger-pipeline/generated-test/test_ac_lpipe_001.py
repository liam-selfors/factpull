# hotdocs-criterion: sha256:9338c4835abc0843c4f646c01237115b5ac662b0e609b7edf4e214b62dee3752
import hashlib
import json
from pathlib import Path

import ledger_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_fact(entity_type, entity_name):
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


def read_jsonl(path):
    out = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                out.append(json.loads(line))
    return out


def expected_digest(facts):
    text = json.dumps(facts, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def expected_run_id(source_id, content_hash, model, prompt_version, pass_no, digest):
    joined = "|".join([source_id, content_hash, model, prompt_version, str(pass_no), digest])
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()[:16]


def test_ac_lpipe_001(tmp_path):
    d = tmp_path
    led = str(d / "led")

    fy = make_fact("risk", "Yellow")
    fs = make_fact("decision", "Ship Friday")
    fs2 = make_fact("decision", "ship friday")

    x1 = {"source_id": "s", "pass_no": 1, "prompt_version": "p", "facts": [[fy, "m1"], [fs, None]]}
    x2 = {"source_id": "s", "pass_no": 2, "prompt_version": "p", "facts": [[fs2, "m2"]]}

    build = ledger_pipeline.record_and_detect(
        [x1, x2], {"s": "h"}, ledger_dir=led, model_name="m", now="2026-12-09T11:00:00Z"
    )

    assert field(build, "runs_added") == 2
    assert field(build, "observations_added") == 3
    assert field(build, "open") == 1
    assert field(build, "accepted") == 0
    assert field(build, "resolved") == 0
    assert dict(field(build, "open_by_kind")) == {"unstable": 1}

    runs = read_jsonl(Path(led) / "runs.jsonl")
    assert len(runs) == 2
    digest1 = expected_digest([[fy, "m1"], [fs, None]])
    rid1 = expected_run_id("s", "h", "m", "p", 1, digest1)
    first = runs[0]
    assert first["run_id"] == rid1
    assert first["output_digest"] == digest1
    assert first["content_hash"] == "h"
    assert first["model"] == "m"
    assert first["started_at"] == "2026-12-09T11:00:00Z"

    observations = read_jsonl(Path(led) / "observations.jsonl")
    assert len(observations) == 3
    assert observations[0]["claim_key"] == "entity|risk|yellow"
    assert observations[0]["message_id"] == "m1"

    events = read_jsonl(Path(led) / "audit.jsonl")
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
    rows = list(field(ob, "rows"))
    assert len(rows) == 1
    columns = list(field(ob, "columns"))
    assert rows[0][columns.index("entity_name")] == "Yellow"

    # Second call: same arguments, later time.
    build2 = ledger_pipeline.record_and_detect(
        [x1, x2], {"s": "h"}, ledger_dir=led, model_name="m", now="2026-12-09T12:00:00Z"
    )
    assert field(build2, "runs_added") == 0
    assert field(build2, "observations_added") == 0
    assert field(build2, "open") == 1
    events2 = read_jsonl(Path(led) / "audit.jsonl")
    assert len(events2) == 1

    # Third call: nothing in the workspace.
    build3 = ledger_pipeline.record_and_detect(
        [], {}, ledger_dir=led, model_name=None, now="2026-12-09T13:00:00Z"
    )
    assert field(build3, "open") == 0
    assert dict(field(build3, "open_by_kind")) == {}
    events3 = read_jsonl(Path(led) / "audit.jsonl")
    assert events3[-1]["action"] == "closed"
    assert events3[-1]["at"] == "2026-12-09T13:00:00Z"

    # output_digest
    assert ledger_pipeline.output_digest([]) == hashlib.sha256(b"[]").hexdigest()[:16]
    assert ledger_pipeline.output_digest([["Zo\u00eb", None]]) == "4c0f3eb357951a17"