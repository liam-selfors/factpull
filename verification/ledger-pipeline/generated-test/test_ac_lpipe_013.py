# hotdocs-criterion: sha256:81b4fd20d5d5901bb6c32ac7b02477a21ca050b64cd85e0e29f80833cbcc70b3
import copy
import json
from pathlib import Path
from types import SimpleNamespace

import ledger_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_fact(source_id, value, quote, start):
    return {
        "kind": "attribute",
        "entity_type": "project",
        "entity_name": "Alpha",
        "attribute": "cost",
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": source_id,
            "location": {"start": start, "end": start + len(quote)},
            "quote": quote,
            "confidence": 0.9,
        },
    }


def make_correct(ledger_dir):
    corrections_path = Path(ledger_dir) / "corrections.jsonl"

    def correct(ledger):
        records = []
        if corrections_path.is_file():
            for line in corrections_path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    records.append(json.loads(line))
        sources = {run["run_id"]: run["source_id"] for run in ledger.runs}
        observations = []
        statuses = []
        for obs in ledger.observations:
            new = dict(obs)
            for rec in records:
                if (sources.get(obs["run_id"]) == rec["source_id"]
                        and obs["fact"].get("attribute") == rec["attribute"]):
                    fact = copy.deepcopy(obs["fact"])
                    new["stated_value"] = fact["value"]
                    fact["value"] = rec["value"]
                    new["fact"] = fact
                    new["correction_id"] = rec["correction_id"]
            observations.append(new)
        for rec in records:
            statuses.append({
                "correction_id": rec["correction_id"],
                "actor": rec["actor"],
                "corrected_at": rec["at"],
                "status": "applied",
            })
        return SimpleNamespace(runs=list(ledger.runs), observations=observations,
                               statuses=statuses, notes={}, disputes=[])

    return correct


def test_ac_lpipe_013(tmp_path):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    d = tmp_path / "ledger"
    d.mkdir()

    fact_a = make_fact("a.txt", "2000", "the alpha cost is 2000", 0)
    fact_b = make_fact("b.txt", "1500", "the alpha cost is 1500", 0)
    extractions = [
        {"source_id": "a.txt", "pass_no": 1, "prompt_version": "v1", "facts": [[fact_a, None]]},
        {"source_id": "b.txt", "pass_no": 1, "prompt_version": "v1", "facts": [[fact_b, None]]},
    ]
    current = {"a.txt": "a" * 64, "b.txt": "b" * 64}
    correct = make_correct(str(d))

    first = ledger_pipeline.record_and_detect(
        copy.deepcopy(extractions), dict(current), ledger_dir=str(d), model_name="m1",
        now="2026-12-26T10:00:00Z", correct=correct, repo_root=str(repo_root))

    (d / "corrections.jsonl").write_text(json.dumps({
        "correction_id": "x1", "actor": "person:liam", "at": "2026-12-26T11:00:00Z",
        "source_id": "b.txt", "attribute": "cost", "value": "1000",
    }) + "\n", encoding="utf-8")

    second = ledger_pipeline.record_and_detect(
        copy.deepcopy(extractions), dict(current), ledger_dir=str(d), model_name="m1",
        now="2026-12-26T12:00:00Z", correct=correct, repo_root=str(repo_root))

    first_fc = [list(x) for x in field(first, "fact_corrections")]
    second_fc = [list(x) for x in field(second, "fact_corrections")]
    assert first_fc == [[None], [None]]
    assert second_fc == [[None], [{"correction_id": "x1", "actor": "person:liam",
                                   "at": "2026-12-26T11:00:00Z", "value": "1000"}]]