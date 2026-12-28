# hotdocs-criterion: sha256:5ce43c400040dbaf0c364f1f130f1dfeb36c0f3e41fdbaf93ec48e4e9c7e3c7c
import dataclasses
import json
import os

import fact_extractor
import fp_records


SOURCE_ID = "sources/memo.txt"
TEXT = "Acme Corp hired Jane Doe as CFO on 3 March 2025."


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def as_plain(value):
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return dataclasses.asdict(value)
    if isinstance(value, dict):
        return {k: as_plain(v) for k, v in value.items()}
    return value


def test_extract_writes_fact_with_evidence_naming_source_range_and_quote(tmp_path):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    log_path = tmp_path / "calls.log"

    def fake_call(system, prompt, schema, *, model, cache_dir=None, timeout=300, runner=None, environ=None):
        with open(str(log_path), "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"model": model, "prompt": prompt}) + "\n")
        return {
            "facts": [
                {
                    "kind": "entity",
                    "entity_type": "organization",
                    "entity_name": "Acme Corp",
                    "quote": "Acme Corp",
                    "confidence": 0.95,
                }
            ]
        }

    chunk = fp_records.chunk_from_dict(
        {
            "source_id": SOURCE_ID,
            "index": 0,
            "start": 0,
            "end": len(TEXT),
            "text": TEXT,
            "page": None,
        }
    )

    result = fact_extractor.extract(
        [chunk],
        model="stub-model",
        call=fake_call,
        cache_dir=None,
        repo_root=str(repo_root),
    )

    # The stub model was called for the sentence.
    assert log_path.is_file()
    calls = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(calls) == 1
    assert TEXT in calls[0]["prompt"]

    facts = list(field(result, "facts"))
    assert len(facts) == 1

    # Write the facts file in the documented facts file format.
    rebuilt = [fp_records.fact_from_dict(as_plain(f)) for f in facts]
    facts_path = os.path.join(str(tmp_path), "facts.jsonl")
    fp_records.write_facts(rebuilt, facts_path)

    # Read the facts file back, both raw and through read_facts.
    with open(facts_path, encoding="utf-8") as fh:
        raw_lines = [line for line in fh.read().splitlines() if line.strip()]
    assert len(raw_lines) >= 1
    raw_facts = [json.loads(line) for line in raw_lines]

    matching = [
        f for f in raw_facts
        if f.get("evidence", {}).get("quote") == "Acme Corp"
    ]
    assert matching, raw_facts
    raw = matching[0]
    evidence = raw["evidence"]
    assert evidence["source_id"] == SOURCE_ID
    location = evidence["location"]
    start = location["start"]
    end = location["end"]
    assert isinstance(start, int) and isinstance(end, int)
    assert 0 <= start < end <= len(TEXT)
    assert TEXT[start:end] == "Acme Corp"
    assert evidence["quote"] == "Acme Corp"

    read_back = fp_records.read_facts(facts_path)
    found = [
        f for f in read_back
        if field(field(f, "evidence"), "quote") == "Acme Corp"
    ]
    assert found
    ev = field(found[0], "evidence")
    assert field(ev, "source_id") == SOURCE_ID
    loc = field(ev, "location")
    assert TEXT[field(loc, "start"):field(loc, "end")] == "Acme Corp"