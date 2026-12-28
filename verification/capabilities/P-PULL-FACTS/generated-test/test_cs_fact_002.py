# hotdocs-criterion: sha256:00de0a3b1a11b718cde3d3c358f03707504ef9c651438d9fbf1fdbdda461a3d4
"""CS-FACT-002: a fact whose quoted span does not occur in its chunk is
rejected with reason "span_not_found" and never reaches the facts file.

Exercised through fact_extractor.extract, the extraction step of
"factpull extract", with a model stub passed as its documented `call`.
"""

import dataclasses
import json

import fact_extractor
import fp_records


SOURCE_ID = "sources/memo.txt"
TEXT = "Acme Corp hired Jane Doe as CFO on 3 March 2025."
GOOD_QUOTE = "Acme Corp"
BAD_QUOTE = "Globex Industries acquired Initech"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def as_plain(value):
    if isinstance(value, dict):
        return {k: as_plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [as_plain(v) for v in value]
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return as_plain(dataclasses.asdict(value))
    return value


def make_stub(calls):
    def call(system, prompt, schema, *, model, cache_dir=None):
        calls.append({"system": system, "prompt": prompt, "model": model, "cache_dir": cache_dir})
        return {
            "facts": [
                {
                    "kind": "entity",
                    "entity_type": "organization",
                    "entity_name": "Acme Corp",
                    "quote": GOOD_QUOTE,
                    "confidence": 0.9,
                },
                {
                    "kind": "entity",
                    "entity_type": "organization",
                    "entity_name": "Globex Industries",
                    "quote": BAD_QUOTE,
                    "confidence": 0.9,
                },
            ]
        }

    return call


def test_fact_with_span_not_in_chunk_is_rejected_span_not_found(tmp_path):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    chunk = fp_records.Chunk(
        source_id=SOURCE_ID, index=0, start=0, end=len(TEXT), text=TEXT, page=None
    )
    calls = []

    result = fact_extractor.extract(
        [chunk],
        model="stub-model",
        call=make_stub(calls),
        cache_dir=None,
        min_confidence=0.5,
        repo_root=str(repo_root),
    )

    assert len(calls) == 1, "the model stub was not called once for the one chunk"

    facts = list(field(result, "facts"))
    rejected = list(field(result, "rejected"))

    # Write the facts file the run produces and read it back.
    facts_path = tmp_path / "facts.jsonl"
    with open(facts_path, "w", encoding="utf-8") as handle:
        for fact in facts:
            handle.write(json.dumps(as_plain(fact), ensure_ascii=False) + "\n")
    lines = [
        json.loads(line)
        for line in facts_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]

    quotes_in_file = [line["evidence"]["quote"] for line in lines]
    names_in_file = [line["entity_name"] for line in lines]

    # The bad fact is not in the facts file.
    assert BAD_QUOTE not in quotes_in_file
    assert "Globex Industries" not in names_in_file
    # The good fact from the same reply is still kept.
    assert GOOD_QUOTE in quotes_in_file
    assert "Acme Corp" in names_in_file

    # The run's report lists it as rejected with reason span_not_found.
    span_rejections = [r for r in rejected if field(r, "reason") == "span_not_found"]
    assert len(span_rejections) == 1, rejected
    rejection = span_rejections[0]
    assert field(rejection, "source_id") == SOURCE_ID
    assert field(rejection, "chunk_index") == 0
    item = as_plain(field(rejection, "item"))
    assert item["quote"] == BAD_QUOTE
    assert item["entity_name"] == "Globex Industries"

    # The good fact was not rejected.
    for r in rejected:
        assert as_plain(field(r, "item")).get("quote") != GOOD_QUOTE