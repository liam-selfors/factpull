# hotdocs-criterion: sha256:0377378ba46b5506ca5c2413f06041d3e181973ae9e81714bdd22cf41dcb987a
"""CS-FACT-001: a fact pulled from a text source carries evidence naming the
source, a character range inside it and the quoted span "Acme Corp".

The model is replaced by a stub `call` with llm-client's documented
signature; extraction runs through fact_extractor.extract and the kept facts
are written to a facts file with fp_records.write_facts, which the test then
reads back as JSON Lines.
"""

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
    if isinstance(value, dict):
        return value
    if dataclasses.is_dataclass(value):
        return dataclasses.asdict(value)
    raise AssertionError("unexpected fact shape: " + repr(type(value)))


def test_cs_fact_001_fact_evidence_names_source_range_and_quote(tmp_path):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    log_path = tmp_path / "calls.log"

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
        source_id=SOURCE_ID, index=0, start=0, end=len(TEXT), text=TEXT, page=None
    )

    result = fact_extractor.extract(
        [chunk],
        model="stub-model",
        call=stub_call,
        cache_dir=None,
        repo_root=str(repo_root),
    )

    # The stub model was consulted for the sentence.
    assert log_path.is_file()
    calls = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(calls) == 1
    assert TEXT in calls[0]["prompt"]

    kept = list(field(result, "facts"))
    assert kept, "no fact was kept; rejected: " + repr(field(result, "rejected"))

    facts = [fp_records.fact_from_dict(as_plain(f)) for f in kept]
    facts_path = os.path.join(str(tmp_path), "facts.jsonl")
    fp_records.write_facts(facts, facts_path)

    with open(facts_path, encoding="utf-8") as fh:
        lines = [json.loads(line) for line in fh if line.strip()]
    assert lines, "facts file is empty"

    matching = []
    for fact in lines:
        evidence = fact["evidence"]
        if evidence.get("quote") == "Acme Corp":
            matching.append(fact)
    assert matching, "no fact in the facts file quotes 'Acme Corp': " + repr(lines)

    fact = matching[0]
    evidence = fact["evidence"]
    assert evidence["source_id"] == SOURCE_ID
    location = evidence["location"]
    start = location["start"]
    end = location["end"]
    assert isinstance(start, int) and isinstance(end, int)
    assert 0 <= start < end <= len(TEXT)
    assert TEXT[start:end] == "Acme Corp"
    assert (start, end) == (0, 9)
    assert evidence["quote"] == "Acme Corp"