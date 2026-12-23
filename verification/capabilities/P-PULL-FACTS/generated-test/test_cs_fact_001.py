# hotdocs-criterion: sha256:4e769e3560560e735ad7a49962fa77f19e88cb0f87b4d6783f50f955b3ce4caf
"""CS-FACT-001: a fact pulled from a text source carries evidence naming the
source, a character range inside it and the quoted span "Acme Corp".

The test drives the documented extraction interface (fact_extractor.extract)
with a model stub passed as its ``call`` argument, writes the facts file in the
documented facts file format and reads it back with fp_records.read_facts.
"""

import dataclasses
import json

import fact_extractor
import fp_records


SOURCE_ID = "sources/memo.txt"
TEXT = "Acme Corp hired Jane Doe as CFO on 3 March 2025."


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def as_dict(obj):
    if isinstance(obj, dict):
        return obj
    try:
        return fp_records.to_dict(obj)
    except Exception:
        return dataclasses.asdict(obj)


def test_cs_fact_001_fact_evidence_names_source_range_and_quote(tmp_path):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    log_path = tmp_path / "calls.log"

    def stub_call(system, prompt, schema, *, model, cache_dir=None):
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"model": model, "prompt": prompt}) + "\n")
        if TEXT in prompt:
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
        return {"facts": []}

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

    # The stub ran for the sentence.
    assert log_path.is_file()
    lines = [l for l in log_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(lines) == 1
    assert TEXT in json.loads(lines[0])["prompt"]

    facts = list(field(result, "facts"))
    assert len(facts) == 1

    # Write the facts file in the documented format and read it back.
    facts_path = tmp_path / "facts.jsonl"
    with open(facts_path, "w", encoding="utf-8") as fh:
        for f in facts:
            fh.write(json.dumps(as_dict(f), ensure_ascii=False) + "\n")

    stored = fp_records.read_facts(str(facts_path))
    assert len(stored) == 1

    matching = []
    for fact in stored:
        evidence = field(fact, "evidence")
        if field(evidence, "quote") == "Acme Corp":
            matching.append(fact)
    assert matching, "no fact with quoted span 'Acme Corp' in the facts file"

    fact = matching[0]
    evidence = field(fact, "evidence")
    assert field(evidence, "source_id") == SOURCE_ID

    location = field(evidence, "location")
    start = field(location, "start")
    end = field(location, "end")
    assert isinstance(start, int) and isinstance(end, int)
    assert 0 <= start < end <= len(TEXT)
    assert TEXT[start:end] == "Acme Corp"
    assert field(evidence, "quote") == "Acme Corp"