# hotdocs-criterion: sha256:663e1197bf5272d4ea21b974b31af483a8886b88fe664879102bcb7d282a92d4
"""CS-FACT-001: a fact pulled from a text source carries evidence naming the
source, a character range inside it and the quoted span "Acme Corp".

Exercises the extract step through its public interface: the text source is
chunked, `fact_extractor.extract` runs with a model stub passed as `call`,
and the kept facts are written as a facts file with `fp_records.write_facts`.
"""

import dataclasses
import json
import os

import fact_extractor
import fp_records


SOURCE_ID = "sources/memo.txt"
TEXT = "Acme Corp hired Jane Doe as CFO on 3 March 2025."


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _as_dict(value):
    if isinstance(value, dict):
        return value
    if dataclasses.is_dataclass(value):
        return dataclasses.asdict(value)
    return dict(vars(value))


def test_extract_writes_fact_with_source_range_and_quote(tmp_path):
    workspace = tmp_path / "ws"
    (workspace / "sources").mkdir(parents=True)
    (workspace / "sources" / "memo.txt").write_text(TEXT, encoding="utf-8")

    repo_root = tmp_path / "repo"
    repo_root.mkdir()

    call_log = tmp_path / "calls.log"

    def model_stub(system, prompt, schema, *, model, cache_dir=None):
        with open(str(call_log), "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"model": model, "prompt": prompt}) + "\n")
        facts = []
        if "Acme Corp" in prompt:
            facts.append({
                "kind": "entity",
                "entity_type": "organization",
                "entity_name": "Acme Corp",
                "quote": "Acme Corp",
                "confidence": 0.95,
            })
        return {"facts": facts}

    source_text = (workspace / "sources" / "memo.txt").read_text(encoding="utf-8")
    chunk = fp_records.chunk_from_dict({
        "source_id": SOURCE_ID,
        "index": 0,
        "start": 0,
        "end": len(source_text),
        "text": source_text,
        "page": None,
    })

    result = fact_extractor.extract(
        [chunk],
        model="stub-model",
        call=model_stub,
        cache_dir=None,
        repo_root=str(repo_root),
    )

    # The model stub was used.
    assert call_log.is_file()
    calls = [l for l in call_log.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(calls) == 1

    kept = list(field(result, "facts"))
    assert kept, "extract kept no facts"

    # Write the facts file (the extractor's Fact class may come from a
    # different module copy, so rebuild through this fp_records).
    facts_path = workspace / ".factpull" / "facts.jsonl"
    os.makedirs(str(facts_path.parent), exist_ok=True)
    rebuilt = [fp_records.fact_from_dict(_as_dict(f)) for f in kept]
    fp_records.write_facts(rebuilt, str(facts_path))

    lines = [l for l in facts_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    records = [json.loads(l) for l in lines]
    assert records

    matching = []
    for rec in records:
        ev = rec["evidence"]
        loc = ev["location"]
        if ev.get("quote") != "Acme Corp":
            continue
        matching.append(rec)
        assert ev["source_id"] == SOURCE_ID
        start, end = loc["start"], loc["end"]
        assert isinstance(start, int) and isinstance(end, int)
        assert 0 <= start < end <= len(source_text)
        assert source_text[start:end] == "Acme Corp"

    assert matching, "no fact in the facts file quotes 'Acme Corp': " + repr(records)

    # The file round-trips through the public reader too.
    read_back = fp_records.read_facts(str(facts_path))
    assert any(
        field(field(f, "evidence"), "quote") == "Acme Corp"
        and field(field(f, "evidence"), "source_id") == SOURCE_ID
        for f in read_back
    )