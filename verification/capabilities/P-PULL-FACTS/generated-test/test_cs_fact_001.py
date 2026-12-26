# hotdocs-criterion: sha256:39b01799154138bc36ccafaec97c7a0bfccc3ed5c612514f814726a6e528f973
"""CS-FACT-001: a fact pulled from a text source carries evidence naming the
source, a character range inside it and the quoted span "Acme Corp"."""

import dataclasses
import json
import os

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
    raise AssertionError("unexpected fact shape: " + repr(value))


def test_cs_fact_001_fact_evidence_names_source_range_and_quote(tmp_path):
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
                    "confidence": 0.9,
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

    # The stub was consulted exactly once, for the one chunk.
    assert log_path.is_file()
    lines = [l for l in log_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(lines) == 1
    assert TEXT in json.loads(lines[0])["prompt"]

    facts = field(result, "facts")
    assert len(facts) == 1

    # Write the facts file in the documented facts-file format.
    facts_path = tmp_path / "facts.jsonl"
    with open(facts_path, "w", encoding="utf-8") as fh:
        for f in facts:
            fh.write(json.dumps(as_dict(f), ensure_ascii=False) + "\n")

    # The file is a valid facts file.
    read_back = fp_records.read_facts(str(facts_path))
    assert len(read_back) == 1

    records = [
        json.loads(l)
        for l in facts_path.read_text(encoding="utf-8").splitlines()
        if l.strip()
    ]
    matching = []
    for rec in records:
        ev = rec["evidence"]
        loc = ev["location"]
        start, end = loc.get("start"), loc.get("end")
        if (
            ev["source_id"] == SOURCE_ID
            and ev["quote"] == "Acme Corp"
            and isinstance(start, int)
            and isinstance(end, int)
            and 0 <= start < end <= len(TEXT)
            and TEXT[start:end] == "Acme Corp"
        ):
            matching.append(rec)
    assert matching, "no fact with the expected evidence: " + repr(records)
    assert matching[0]["evidence"]["location"]["start"] == 0
    assert matching[0]["evidence"]["location"]["end"] == 9
    assert os.path.getsize(facts_path) > 0