# hotdocs-criterion: sha256:60779f71aeff2c2fc08b27ce9630c9fd3046edf51a2ecaf344358badfa771e1d
"""CS-FACT-001: a fact pulled from a text source carries evidence naming the
source, a character range inside it and the quoted span "Acme Corp"."""

import dataclasses
import json

import fact_extractor
import fp_records


TEXT = "Acme Corp hired Jane Doe as CFO on 3 March 2025."
SOURCE_ID = "sources/memo.md"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def as_dict(obj):
    if isinstance(obj, dict):
        return obj
    if dataclasses.is_dataclass(obj):
        return dataclasses.asdict(obj)
    return fp_records.to_dict(obj)


def test_cs_fact_001_fact_evidence_names_source_range_and_quote(tmp_path):
    log_path = tmp_path / "calls.log"

    def stub_call(system, prompt, schema, *, model, cache_dir=None, **kwargs):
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
        repo_root=str(tmp_path),
    )

    # The model stub was consulted for the sentence.
    assert log_path.is_file()
    lines = [l for l in log_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(lines) == 1
    assert TEXT in json.loads(lines[0])["prompt"]

    facts = field(result, "facts")
    assert len(facts) >= 1

    # Write the facts file and read it back, as the extract step records it.
    facts_path = tmp_path / "facts.jsonl"
    rebuilt = [fp_records.fact_from_dict(as_dict(f)) for f in facts]
    fp_records.write_facts(rebuilt, str(facts_path))
    assert facts_path.is_file()

    stored = fp_records.read_facts(str(facts_path))
    raw_lines = [
        json.loads(l)
        for l in facts_path.read_text(encoding="utf-8").splitlines()
        if l.strip()
    ]
    assert len(stored) == len(raw_lines) >= 1

    def matches(evidence):
        if field(evidence, "source_id") != SOURCE_ID:
            return False
        if field(evidence, "quote") != "Acme Corp":
            return False
        location = field(evidence, "location")
        start = field(location, "start")
        end = field(location, "end")
        if not isinstance(start, int) or not isinstance(end, int):
            return False
        if not (0 <= start < end <= len(TEXT)):
            return False
        return TEXT[start:end] == "Acme Corp"

    assert any(matches(field(f, "evidence")) for f in stored)
    assert any(matches(line["evidence"]) for line in raw_lines)