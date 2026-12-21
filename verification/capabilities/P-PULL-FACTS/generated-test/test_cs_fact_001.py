# hotdocs-criterion: sha256:c04893b139f2269174b524e82782a23ce2d133aed2f9b25aacd9b39597888fd1
"""CS-FACT-001: a fact pulled from a text source carries evidence naming the
source, a character range inside it and the quoted span "Acme Corp".

"factpull extract" is exercised through its documented public pieces: the
fact extractor reads the source's chunk with a stub model, and the kept facts
are written to a facts file with fp-records' facts file format, then read back.
"""

import json
from pathlib import Path

import fact_extractor
import fp_records


SOURCE_ID = "sources/memo.txt"
TEXT = "Acme Corp hired Jane Doe as CFO on 3 March 2025."


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tool_root():
    here = Path(fact_extractor.__file__).resolve()
    for parent in here.parents:
        if parent.name == "gen":
            return str(parent.parent)
    return "."


def _to_plain(value):
    """Turn a value the target returned into plain dicts/lists/scalars."""
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if isinstance(value, dict):
        return {k: _to_plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_to_plain(v) for v in value]
    if hasattr(value, "__dataclass_fields__"):
        return {k: _to_plain(getattr(value, k)) for k in value.__dataclass_fields__}
    return value


def test_facts_file_holds_fact_with_evidence_for_acme_corp(tmp_path):
    calls = []

    def stub_call(system, prompt, schema, *, model, cache_dir=None):
        calls.append({"system": system, "prompt": prompt, "model": model})
        return {
            "facts": [
                {
                    "kind": "entity",
                    "entity_type": "company",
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
        [chunk],
        model="stub-model",
        call=stub_call,
        cache_dir=None,
        repo_root=_tool_root(),
    )

    # The stub model was asked about this source's sentence.
    assert len(calls) == 1
    assert TEXT in calls[0]["prompt"]
    assert SOURCE_ID in calls[0]["prompt"]

    kept = field(result, "facts")
    assert len(kept) == 1

    # Write the facts file in the documented format and read it back.
    facts = [fp_records.fact_from_dict(_to_plain(f)) for f in kept]
    facts_path = tmp_path / "facts.jsonl"
    fp_records.write_facts(facts, str(facts_path))

    raw_lines = [
        line for line in facts_path.read_text(encoding="utf-8").splitlines() if line.strip()
    ]
    assert len(raw_lines) == 1
    raw = json.loads(raw_lines[0])
    assert raw["evidence"]["source_id"] == SOURCE_ID
    assert raw["evidence"]["quote"] == "Acme Corp"

    read_back = fp_records.read_facts(str(facts_path))
    matching = []
    for fact in read_back:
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
    assert isinstance(start, int) and isinstance(end, int)
    assert 0 <= start < end <= len(TEXT)
    assert TEXT[start:end] == "Acme Corp"
    assert (start, end) == (0, 9)