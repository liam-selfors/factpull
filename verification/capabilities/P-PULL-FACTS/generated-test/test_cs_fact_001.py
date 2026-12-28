# hotdocs-criterion: sha256:388f3b0cbc0133979d9f5f9f4d22d6860f27e83b37451eda06e6386959a3bde2
"""CS-FACT-001: a fact pulled from a text source carries evidence naming the
source, a character range inside it and the quoted span "Acme Corp".

"factpull extract" is exercised through its public pieces: fact-extractor's
extract() over the source's chunk, with a model stub passed as `call`, and the
facts file written and read with fp-records' write_facts / read_facts.
"""

import dataclasses
import json

import fact_extractor
import fp_records


SOURCE_ID = "sources/memo.txt"
TEXT = "Acme Corp hired Jane Doe as CFO on 3 March 2025."


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def as_plain_dict(value):
    if isinstance(value, dict):
        return value
    return dataclasses.asdict(value)


def test_extracted_fact_evidence_names_source_range_and_quote(tmp_path):
    log_path = tmp_path / "model_calls.log"

    def stub_call(system, prompt, schema, *, model, cache_dir=None):
        with open(str(log_path), "a", encoding="utf-8") as fh:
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
        [chunk], model="stub-model", call=stub_call, cache_dir=None
    )

    # The model stub was asked about that sentence.
    lines = [l for l in log_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(lines) == 1
    assert TEXT in json.loads(lines[0])["prompt"]

    facts = list(field(result, "facts"))
    assert len(facts) == 1

    # Write the facts file and read it back.
    facts_path = tmp_path / "facts.jsonl"
    own_facts = [fp_records.fact_from_dict(as_plain_dict(f)) for f in facts]
    fp_records.write_facts(own_facts, str(facts_path))
    stored = fp_records.read_facts(str(facts_path))
    assert len(stored) == 1

    matching = []
    for fact in stored:
        evidence = field(fact, "evidence")
        if field(evidence, "quote") == "Acme Corp":
            matching.append(fact)
    assert matching, "no fact in the facts file quotes 'Acme Corp'"

    fact = matching[0]
    evidence = field(fact, "evidence")
    assert field(evidence, "source_id") == SOURCE_ID
    assert field(evidence, "quote") == "Acme Corp"

    location = field(evidence, "location")
    start = field(location, "start")
    end = field(location, "end")
    assert isinstance(start, int) and not isinstance(start, bool)
    assert isinstance(end, int) and not isinstance(end, bool)
    assert 0 <= start < end <= len(TEXT)
    assert TEXT[start:end] == "Acme Corp"
    assert (start, end) == (0, 9)