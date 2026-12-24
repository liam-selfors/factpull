# hotdocs-criterion: sha256:8ea0a23d29aa0ee42739214c9ef34e62ad96944a9c0c762d935908dce68641cc
import hashlib
import json
from pathlib import Path

import ledger_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def read_jsonl(path):
    out = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                out.append(json.loads(line))
    return out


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


def expected_run_id(source_id, content_hash, model, prompt_version, pass_no, digest):
    text = "|".join([source_id, content_hash, model, prompt_version, str(pass_no), digest])
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def expected_digest(facts):
    text = json.dumps(facts, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def test_ac_lpipe_001(tmp_path):
    d = tmp_path / "d"
    d.mkdir()
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    led = d / "led"

    fy = make_fact("risk", "Yellow")
    fs = make_fact("decision", "Ship Friday")
    fs2 = make_fact("decision", "ship friday")

    x1 = {"source_id": "s", "pass_no": 1, "prompt_version": "p", "facts": [[fy, "m1"], [fs, None]]}
    x2 = {"source_id": "s", "pass_no": 2, "prompt_version": "p", "facts": [[fs2, "m2"]]}

    build = ledger_pipeline.record_and_detect(
        [x1, x2], {"s": "h"}, ledger_dir=str(led), model_name="m",
        now="2026-12-09T11:00:00Z", repo_root=str(repo_root),
    )

    assert field(build, "runs_added") == 2
    assert field(build, "observations_added") == 3
    assert field(build, "open") == 1
    assert field(build, "accepted") == 0
    assert field(build, "resolved") == 0
    assert dict(field(build, "open_by_kind")) == {"unstable": 1}

    digest1 = expected_digest([[fy, "m1"], [fs, None]])
    assert ledger_pipeline.output_digest([[fy, "m1"], [fs, None]]) == digest1
    rid1 = expected_run_id("s", "h", "m", "p", 1, digest1)

    runs = read_jsonl(led / "runs.jsonl")
    assert len(runs) == 2
    first = runs[0]
    assert first["run_id"] == rid1
    assert first["output_digest"] == digest1
    assert first["content_hash"] == "h"
    assert first["model"] == "m"
    assert first["started_at"] == "2026-12-09T11:00:00Z"

    observations = read_jsonl(led / "observations.jsonl")
    assert len(observations) == 3
    assert observations[0]["claim_key"] == "entity|risk|yellow"
    assert observations[0]["message_id"] == "m1"

    audit = read_jsonl(led / "audit.jsonl")
    assert len(audit) == 1
    assert audit[0]["action"] == "opened"
    assert audit[0]["actor"] == "rule:detector"

    model = field(build, "model")
    entity_types = field(model, "entity_types")
    assert field(entity_types[0], "name") == "extraction_run"

    batches = field(build, "batches")
    open_batches = [b for b in batches if field(b, "entity") == "open_discrepancy"]
    assert len(open_batches) == 1
    ob = open_batches[0]
    columns = list(field(ob, "columns"))
    rows = list(field(ob, "rows"))
    assert len(rows) == 1
    assert rows[0][columns.index("entity_name")] == "Yellow"

    # Second call: same arguments, later now.
    build2 = ledger_pipeline.record_and_detect(
        [x1, x2], {"s": "h"}, ledger_dir=str(led), model_name="m",
        now="2026-12-09T12:00:00Z", repo_root=str(repo_root),
    )
    assert field(build2, "runs_added") == 0
    assert field(build2, "observations_added") == 0
    assert field(build2, "open") == 1
    assert len(read_jsonl(led / "audit.jsonl")) == 1

    # Third call: nothing current.
    build3 = ledger_pipeline.record_and_detect(
        [], {}, ledger_dir=str(led), model_name=None,
        now="2026-12-09T13:00:00Z", repo_root=str(repo_root),
    )
    assert field(build3, "open") == 0
    assert dict(field(build3, "open_by_kind")) == {}
    audit3 = read_jsonl(led / "audit.jsonl")
    assert audit3[-1]["action"] == "closed"
    assert audit3[-1]["at"] == "2026-12-09T13:00:00Z"

    # output_digest
    assert ledger_pipeline.output_digest([]) == hashlib.sha256(b"[]").hexdigest()[:16]
    assert ledger_pipeline.output_digest([["Zoë", None]]) == "4c0f3eb357951a17"