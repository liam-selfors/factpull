# hotdocs-criterion: sha256:e7e3c4dde166aaac113381c3a4a52c790d7551a0c66acacf071ee7a4014b7dbe
import dataclasses
import json
import os

import fact_extractor
import fp_records


TEXT = "Acme Corp hired Jane Doe as CFO on 3 March 2025."
SOURCE_ID = "sources/memo.txt"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def to_plain(value):
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return dataclasses.asdict(value)
    return value


def test_cs_fact_001_extracted_fact_carries_evidence(tmp_path):
    workspace = tmp_path / "ws"
    (workspace / "sources").mkdir(parents=True)
    source_path = workspace / "sources" / "memo.txt"
    source_path.write_text(TEXT, encoding="utf-8")

    empty_repo_root = tmp_path / "repo"
    empty_repo_root.mkdir()

    log_path = tmp_path / "stub_calls.log"

    def stub_call(system, prompt, schema, *, model, cache_dir=None):
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"model": model, "prompt": prompt}) + "\n")
        facts = []
        if "Acme Corp hired Jane Doe" in prompt:
            facts.append({
                "kind": "entity",
                "entity_type": "organization",
                "entity_name": "Acme Corp",
                "quote": "Acme Corp",
                "confidence": 0.95,
            })
        return {"facts": facts}

    chunk = fp_records.chunk_from_dict({
        "source_id": SOURCE_ID,
        "index": 0,
        "start": 0,
        "end": len(TEXT),
        "text": TEXT,
        "page": None,
    })

    result = fact_extractor.extract(
        [chunk],
        model="stub-model",
        call=stub_call,
        cache_dir=None,
        repo_root=str(empty_repo_root),
    )

    # The stub was really used.
    assert log_path.is_file()
    lines = [l for l in log_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(lines) == 1

    facts = list(field(result, "facts"))
    assert len(facts) >= 1

    # Write the facts file and read it back.
    facts_path = workspace / ".factpull" / "facts.jsonl"
    os.makedirs(facts_path.parent, exist_ok=True)
    own_facts = [fp_records.fact_from_dict(to_plain(f)) for f in facts]
    fp_records.write_facts(own_facts, str(facts_path))
    read_back = fp_records.read_facts(str(facts_path))
    assert len(read_back) == len(facts)

    matching = []
    for fact in read_back:
        evidence = field(fact, "evidence")
        if field(evidence, "quote") == "Acme Corp":
            matching.append(fact)
    assert matching, "no fact with quoted span 'Acme Corp' in the facts file"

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