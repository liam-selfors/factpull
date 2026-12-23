# hotdocs-criterion: sha256:c500ac12c60a5fb85e66b49772a24c5bba680700bf2a2722ee052e8cf8a3f352
"""CS-FACT-001: a fact pulled from a text source carries evidence naming the
source, a character range inside it and the quoted span "Acme Corp".

The extraction step ("factpull extract") is exercised through its public
library interface: fact_extractor.extract over the source's chunk with a
model stub, then the kept facts written to a facts file with
fp_records.write_facts and read back with fp_records.read_facts.
"""

import dataclasses
import json
from pathlib import Path

import fact_extractor
import fp_records


SOURCE_ID = "sources/memo.txt"
TEXT = "Acme Corp hired Jane Doe as CFO on 3 March 2025."


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def as_dict(value):
    if isinstance(value, dict):
        return value
    if dataclasses.is_dataclass(value):
        return dataclasses.asdict(value)
    return value


def tool_root():
    gen = next(p for p in Path(fact_extractor.__file__).resolve().parents if p.name == "gen")
    return str(gen.parent)


def test_extracted_fact_carries_source_range_and_quoted_span(tmp_path):
    log_path = tmp_path / "model_calls.log"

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
                    "confidence": 0.9,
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
        call=stub_call,
        cache_dir=None,
        repo_root=tool_root(),
    )

    # The stub model was consulted for the sentence.
    calls = [line for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(calls) == 1
    assert TEXT in json.loads(calls[0])["prompt"]

    kept = list(field(result, "facts"))
    assert len(kept) == 1, field(result, "rejected")

    # Write the facts file and read it back.
    facts = [fp_records.fact_from_dict(as_dict(f)) for f in kept]
    facts_path = tmp_path / "facts.jsonl"
    fp_records.write_facts(facts, str(facts_path))
    stored = fp_records.read_facts(str(facts_path))

    matching = []
    for fact in stored:
        evidence = field(fact, "evidence")
        if field(evidence, "quote") == "Acme Corp":
            matching.append(fact)
    assert len(matching) == 1

    evidence = field(matching[0], "evidence")
    assert field(evidence, "source_id") == SOURCE_ID

    location = field(evidence, "location")
    start = field(location, "start")
    end = field(location, "end")
    assert isinstance(start, int) and isinstance(end, int)
    assert 0 <= start < end <= len(TEXT)
    assert TEXT[start:end] == "Acme Corp"
    assert field(evidence, "quote") == "Acme Corp"

    # The raw file line also holds the evidence as written.
    lines = [l for l in facts_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(lines) == 1
    raw = json.loads(lines[0])
    assert raw["evidence"]["source_id"] == SOURCE_ID
    assert raw["evidence"]["quote"] == "Acme Corp"
    assert raw["evidence"]["location"]["start"] == start
    assert raw["evidence"]["location"]["end"] == end