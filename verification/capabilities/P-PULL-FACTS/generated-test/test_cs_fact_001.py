# hotdocs-criterion: sha256:1cce43d6d556b74667a7e152ab3a2ca8b7801a3a825de102f3c7dba9ff016bd2
"""CS-FACT-001: a fact pulled from a text source carries evidence naming the
source, a character range inside it and the quoted span "Acme Corp".

"factpull extract" is exercised through its public pieces: the text source
is one chunk, `fact_extractor.extract` runs with a model stub passed as its
documented `call` argument, and the kept facts are written as the facts file
with `fp_records.write_facts`, then read back from that file.
"""

import json

import fact_extractor
import fp_records


SOURCE_ID = "sources/memo.txt"
TEXT = "Acme Corp hired Jane Doe as CFO on 3 March 2025."
MODEL = "claude-sonnet-5-5"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_stub(log_path):
    def stub_call(system, prompt, schema, *, model, cache_dir=None):
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"prompt": prompt, "model": model}) + "\n")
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

    return stub_call


def test_extracted_fact_has_evidence_with_source_range_and_quote(tmp_path):
    log_path = tmp_path / "stub-calls.log"
    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    chunk = fp_records.Chunk(
        source_id=SOURCE_ID, index=0, start=0, end=len(TEXT), text=TEXT, page=None
    )

    result = fact_extractor.extract(
        [chunk],
        model=MODEL,
        call=make_stub(str(log_path)),
        cache_dir=None,
        min_confidence=0.5,
        repo_root=str(repo_root),
    )

    # The stub was called once, for the chunk holding the sentence.
    calls = [json.loads(line) for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(calls) == 1
    assert TEXT in calls[0]["prompt"]

    facts = list(field(result, "facts"))
    assert facts, "no fact was kept: %r" % (field(result, "rejected"),)

    facts_path = tmp_path / ".factpull" / "facts.jsonl"
    facts_path.parent.mkdir(parents=True)
    fp_records.write_facts(facts, str(facts_path))

    # Read the facts file itself.
    lines = [line for line in facts_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert lines
    raw_facts = [json.loads(line) for line in lines]

    matching = []
    for raw in raw_facts:
        evidence = raw["evidence"]
        location = evidence["location"]
        if evidence.get("quote") != "Acme Corp":
            continue
        if evidence.get("source_id") != SOURCE_ID:
            continue
        start, end = location.get("start"), location.get("end")
        if not isinstance(start, int) or not isinstance(end, int):
            continue
        if not (0 <= start < end <= len(TEXT)):
            continue
        if TEXT[start:end] != "Acme Corp":
            continue
        matching.append(raw)
    assert matching, "no fact with the expected evidence in %r" % (raw_facts,)

    # The file reads back as facts with the same evidence.
    read_back = fp_records.read_facts(str(facts_path))
    found = False
    for fact in read_back:
        evidence = field(fact, "evidence")
        location = field(evidence, "location")
        start = field(location, "start")
        end = field(location, "end")
        if (
            field(evidence, "source_id") == SOURCE_ID
            and field(evidence, "quote") == "Acme Corp"
            and isinstance(start, int)
            and isinstance(end, int)
            and 0 <= start < end <= len(TEXT)
            and TEXT[start:end] == "Acme Corp"
        ):
            found = True
    assert found