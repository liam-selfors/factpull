# hotdocs-criterion: sha256:7e5360884d2d987f5cf3c32bbe9db9b9abdd5cb2a82a8d21fac1b667e4318843
"""CS-FACT-001: a fact pulled from text carries evidence naming the source,
a character range inside it and the quoted span "Acme Corp"."""

import dataclasses
import json
import os

import fact_extractor
import fp_records


TEXT = "Acme Corp hired Jane Doe as CFO on 3 March 2025."
SOURCE_ID = "sources/memo.txt"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def as_dict(value):
    if isinstance(value, dict):
        return value
    if dataclasses.is_dataclass(value):
        return dataclasses.asdict(value)
    return dict(vars(value))


def test_cs_fact_001_facts_file_holds_fact_with_evidence(tmp_path):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    log_path = tmp_path / "stub_calls.log"

    def stub_call(system, prompt, schema, *, model, cache_dir=None):
        with open(log_path, "a", encoding="utf-8") as fh:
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

    chunk = fp_records.Chunk(
        source_id=SOURCE_ID,
        index=0,
        start=0,
        end=len(TEXT),
        text=TEXT,
        page=None,
    )

    result = fact_extractor.extract(
        [chunk],
        model="stub-model",
        call=stub_call,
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

    # Write the facts file in the documented facts-file format.
    facts_path = os.path.join(str(tmp_path), "facts.jsonl")
    rebuilt = [fp_records.fact_from_dict(as_dict(f)) for f in facts]
    fp_records.write_facts(rebuilt, facts_path)

    lines = [line for line in open(facts_path, encoding="utf-8").read().splitlines() if line.strip()]
    assert len(lines) == 1
    stored = json.loads(lines[0])

    evidence = stored["evidence"]
    assert evidence["source_id"] == SOURCE_ID
    assert evidence["quote"] == "Acme Corp"

    location = evidence["location"]
    start = location["start"]
    end = location["end"]
    assert isinstance(start, int) and isinstance(end, int)
    assert 0 <= start < end <= len(TEXT)
    assert TEXT[start:end] == "Acme Corp"

    # Reading back gives the same fact.
    assert fp_records.read_facts(facts_path) == rebuilt