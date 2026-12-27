# hotdocs-criterion: sha256:b8a62d5538cd73757e97f3e47f4d268fef67e075b935c8d300737d609776bca3
"""CS-FACT-001: a fact pulled from a text source carries evidence naming the
source, a character range inside it and the quoted span "Acme Corp".

The extraction step ("factpull extract") is exercised through its documented
public pieces: `fact_extractor.extract` over the source's chunk, with a model
stub passed as `call`, and the facts file written with `fp_records.write_facts`
(the documented facts file format), then read back.
"""

import dataclasses
import json

import fact_extractor
import fp_records


SOURCE_ID = "sources/memo.txt"
TEXT = "Acme Corp hired Jane Doe as CFO on 3 March 2025."


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def to_plain(value):
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return dataclasses.asdict(value)
    return value


def test_cs_fact_001_fact_evidence_names_source_range_and_quote(tmp_path):
    log_path = tmp_path / "model-calls.log"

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

    src_dir = tmp_path / "sources"
    src_dir.mkdir()
    (src_dir / "memo.txt").write_text(TEXT, encoding="utf-8")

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
        min_confidence=0.5,
        repo_root=str(tmp_path),
    )

    # The stub was consulted for the sentence.
    calls = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(calls) == 1
    assert TEXT in calls[0]["prompt"]
    assert SOURCE_ID in calls[0]["prompt"]

    facts = list(field(result, "facts"))
    assert len(facts) == 1, "expected the stubbed fact to be kept, got rejections: %r" % (
        field(result, "rejected"),
    )

    # Write the facts file in the documented format.
    rebuilt = [fp_records.fact_from_dict(to_plain(f)) for f in facts]
    facts_path = tmp_path / ".factpull" / "facts.jsonl"
    facts_path.parent.mkdir(parents=True, exist_ok=True)
    fp_records.write_facts(rebuilt, str(facts_path))

    # Read the facts file as raw JSON Lines.
    lines = [l for l in facts_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(lines) == 1
    raw = json.loads(lines[0])

    matching = []
    for candidate in [raw]:
        evidence = candidate["evidence"]
        if evidence.get("quote") == "Acme Corp":
            matching.append(candidate)
    assert matching, "no fact in the facts file quotes 'Acme Corp': %r" % (raw,)

    fact = matching[0]
    evidence = fact["evidence"]
    assert evidence["source_id"] == SOURCE_ID
    assert evidence["quote"] == "Acme Corp"
    location = evidence["location"]
    start = location["start"]
    end = location["end"]
    assert isinstance(start, int) and not isinstance(start, bool)
    assert isinstance(end, int) and not isinstance(end, bool)
    assert 0 <= start < end <= len(TEXT)
    assert TEXT[start:end] == "Acme Corp"

    # And through the documented reader, too.
    read_back = fp_records.read_facts(str(facts_path))
    assert len(read_back) == 1
    ev = field(read_back[0], "evidence")
    assert field(ev, "source_id") == SOURCE_ID
    assert field(ev, "quote") == "Acme Corp"
    loc = field(ev, "location")
    assert TEXT[field(loc, "start"):field(loc, "end")] == "Acme Corp"