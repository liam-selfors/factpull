# hotdocs-criterion: sha256:27cfdb4c35bd1922d6f0c67fad8a200a82187daefad9c36a3ab6e850645c56f3
import json
import os

import fact_extractor
import fp_records


TEXT = "Acme Corp hired Jane Doe as CFO on 3 March 2025."
SOURCE_ID = "sources/memo.txt"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_cs_fact_001_fact_evidence_names_source_range_and_quote(tmp_path):
    workspace = tmp_path / "ws"
    (workspace / "sources").mkdir(parents=True)
    source_path = workspace / "sources" / "memo.txt"
    source_path.write_text(TEXT, encoding="utf-8")

    log_path = tmp_path / "calls.log"

    def stub_call(system, prompt, schema, *, model, cache_dir=None):
        with open(str(log_path), "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"model": model, "prompt": prompt}) + "\n")
        assert TEXT in prompt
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

    text = source_path.read_text(encoding="utf-8")
    chunk = fp_records.chunk_from_dict(
        {
            "source_id": SOURCE_ID,
            "index": 0,
            "start": 0,
            "end": len(text),
            "text": text,
            "page": None,
        }
    )

    result = fact_extractor.extract(
        [chunk],
        model="stub-model",
        call=stub_call,
        cache_dir=None,
        repo_root=str(tmp_path),
    )

    assert log_path.is_file()
    calls = [l for l in log_path.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(calls) == 1

    facts = field(result, "facts")
    facts_path = os.path.join(str(workspace), ".factpull", "facts.jsonl")
    os.makedirs(os.path.dirname(facts_path), exist_ok=True)
    fp_records.write_facts(list(facts), facts_path)

    # Read the facts file back as raw JSON lines.
    with open(facts_path, encoding="utf-8") as fh:
        lines = [json.loads(l) for l in fh if l.strip()]
    assert lines, "facts file holds no fact"

    matching = []
    for d in lines:
        ev = d["evidence"]
        if ev["quote"] == "Acme Corp":
            matching.append(d)
    assert matching, "no fact with quoted span 'Acme Corp' in facts file"

    fact = matching[0]
    ev = fact["evidence"]
    assert ev["source_id"] == SOURCE_ID
    loc = ev["location"]
    start = loc["start"]
    end = loc["end"]
    assert isinstance(start, int) and isinstance(end, int)
    assert 0 <= start < end <= len(TEXT)
    assert TEXT[start:end] == "Acme Corp"
    assert ev["quote"] == "Acme Corp"

    # The facts file also round-trips through read_facts.
    read_back = fp_records.read_facts(facts_path)
    quotes = [field(field(f, "evidence"), "quote") for f in read_back]
    assert "Acme Corp" in quotes