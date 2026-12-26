# hotdocs-criterion: sha256:4d832d6e9657116613a4d2cb85a71f4fea7df45b2802f95502ecee4a99751d26
"""CS-FACT-001: a fact pulled from a text source carries evidence naming the
source, a character range inside it and the quoted span "Acme Corp"."""

import dataclasses
import json

import fact_extractor
import fp_records


TEXT = "Acme Corp hired Jane Doe as CFO on 3 March 2025."
SOURCE_ID = "sources/memo.txt"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def as_plain(value):
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return dataclasses.asdict(value)
    return value


def test_extract_writes_fact_with_evidence(tmp_path):
    log_path = tmp_path / "stub_calls.log"
    repo_root = tmp_path / "repo"
    repo_root.mkdir()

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
        repo_root=str(repo_root),
    )

    # The stub was consulted for the sentence.
    calls = [json.loads(l) for l in log_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(calls) == 1
    assert TEXT in calls[0]["prompt"]

    facts = list(field(result, "facts"))
    assert facts, "extractor kept no fact; rejected: " + repr(field(result, "rejected"))

    # Write the facts file in the documented facts-file format.
    rebuilt = [fp_records.fact_from_dict(as_plain(f)) for f in facts]
    facts_path = tmp_path / "facts.jsonl"
    fp_records.write_facts(rebuilt, str(facts_path))

    lines = [l for l in facts_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    records = [json.loads(l) for l in lines]
    assert records

    matching = []
    for rec in records:
        ev = rec["evidence"]
        loc = ev["location"]
        if ev["source_id"] != SOURCE_ID:
            continue
        if ev["quote"] != "Acme Corp":
            continue
        start, end = loc["start"], loc["end"]
        if not (isinstance(start, int) and isinstance(end, int)):
            continue
        if not (0 <= start < end <= len(TEXT)):
            continue
        if TEXT[start:end] != "Acme Corp":
            continue
        matching.append(rec)

    assert matching, "no fact with the expected evidence in " + repr(records)
    assert matching[0]["entity_name"] == "Acme Corp"