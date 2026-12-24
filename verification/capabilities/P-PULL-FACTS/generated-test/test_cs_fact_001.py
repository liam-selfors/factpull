# hotdocs-criterion: sha256:25b6b98ab61fd2b3fe2f3509c34e3b5e74f40406155d05a1458aa76b377623a9
"""CS-FACT-001: a fact pulled from a text source carries evidence that names
the source, a character range inside it and the quoted span "Acme Corp".

The model is replaced by a stub `call` (the documented call parameter of
fact-extractor's `extract`), and the kept facts are written to a facts file
with fp-records' `write_facts`, then read back from that file.
"""

import dataclasses
import json

import fact_extractor
import fp_records


SOURCE_ID = "sources/memo.txt"
TEXT = "Acme Corp hired Jane Doe as CFO on 3 March 2025."


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def as_plain(value):
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return dataclasses.asdict(value)
    return value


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
        [chunk], model="stub-model", call=stub_call, cache_dir=None
    )

    # The stub model was consulted for the sentence.
    assert log_path.is_file()
    calls = [json.loads(l) for l in log_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(calls) == 1
    assert TEXT in calls[0]["prompt"]
    assert SOURCE_ID in calls[0]["prompt"]

    facts = list(field(result, "facts"))
    assert facts, "no fact kept; rejected: " + repr(field(result, "rejected"))

    # Write the facts file and read it back.
    facts_path = tmp_path / "facts.jsonl"
    rebuilt = [fp_records.fact_from_dict(as_plain(f)) for f in facts]
    fp_records.write_facts(rebuilt, str(facts_path))
    assert facts_path.is_file()

    raw_lines = [l for l in facts_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert raw_lines
    read_back = fp_records.read_facts(str(facts_path))
    assert len(read_back) == len(raw_lines)

    matching = []
    for fact in read_back:
        evidence = field(fact, "evidence")
        if field(evidence, "quote") == "Acme Corp":
            matching.append(fact)
    assert matching, "facts file holds no fact quoting 'Acme Corp'"

    fact = matching[0]
    evidence = field(fact, "evidence")
    assert field(evidence, "source_id") == SOURCE_ID
    location = field(evidence, "location")
    start = field(location, "start")
    end = field(location, "end")
    assert isinstance(start, int) and not isinstance(start, bool)
    assert isinstance(end, int) and not isinstance(end, bool)
    assert 0 <= start < end <= len(TEXT)
    assert TEXT[start:end] == "Acme Corp"

    # The raw line of the facts file carries the same evidence.
    found_raw = False
    for line in raw_lines:
        d = json.loads(line)
        ev = d.get("evidence") or {}
        if ev.get("quote") == "Acme Corp":
            assert ev.get("source_id") == SOURCE_ID
            loc = ev.get("location") or {}
            assert loc.get("start") == start
            assert loc.get("end") == end
            found_raw = True
    assert found_raw