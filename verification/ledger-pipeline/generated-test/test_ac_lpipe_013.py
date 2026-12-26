# hotdocs-criterion: sha256:b87d50e298424b674f2d0d85663f31d4feebbc847213f3e26ccf40ae24244e37
"""AC-LPIPE-013: fact_corrections of the two record_and_detect calls of AC-LPIPE-012.

Two extractions (one fact each, from two sources) are recorded into ledger
directory d twice. Between the calls a correction record (x1, by
person:liam, value "1000") is written into d; the `correct` function given
to both calls applies the corrections recorded in d. The first call has no
correction to apply; the second corrects the second extraction's fact.
"""

import copy
import hashlib
import json
import os
import types

import ledger_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _hash(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _fact(source_id, value, quote):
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
            "location": {"start": 0, "end": len(quote)},
            "quote": quote,
            "confidence": 0.9,
        },
    }


RECORD_FILE = "test_corrections.jsonl"


def _make_correct(d):
    def correct(ledger):
        runs = list(field(ledger, "runs"))
        observations = [dict(o) for o in field(ledger, "observations")]
        statuses = []
        path = os.path.join(d, RECORD_FILE)
        records = []
        if os.path.exists(path):
            with open(path, encoding="utf-8") as fh:
                for line in fh:
                    if line.strip():
                        records.append(json.loads(line))
        source_of = {r["run_id"]: r["source_id"] for r in runs}
        for rec in records:
            hit = False
            for i, obs in enumerate(observations):
                if (source_of.get(obs["run_id"]) == rec["source_id"]
                        and obs["fact"].get("attribute") == "cost"):
                    new_obs = dict(obs)
                    new_fact = copy.deepcopy(obs["fact"])
                    new_obs["stated_value"] = new_fact["value"]
                    new_fact["value"] = rec["value"]
                    new_obs["fact"] = new_fact
                    new_obs["correction_id"] = rec["correction_id"]
                    observations[i] = new_obs
                    hit = True
            statuses.append({
                "correction_id": rec["correction_id"],
                "actor": rec["actor"],
                "corrected_at": rec["at"],
                "status": "applied" if hit else "unmatched",
            })
        return types.SimpleNamespace(
            runs=runs, observations=observations, statuses=statuses,
            notes={}, disputes=[])
    return correct


def test_ac_lpipe_013_fact_corrections_of_both_calls(tmp_path):
    repo_root = tmp_path / "repo"
    repo_root.mkdir()
    d = str(tmp_path / "ledger")
    os.makedirs(d, exist_ok=True)

    quote_a = "The alpha project costs 2000."
    quote_b = "The alpha project costs 1200."
    current = {"a.txt": _hash("source a"), "b.txt": _hash("source b")}
    extractions = [
        {"source_id": "a.txt", "pass_no": 1, "prompt_version": "v1",
         "facts": [[_fact("a.txt", "2000", quote_a), None]]},
        {"source_id": "b.txt", "pass_no": 1, "prompt_version": "v1",
         "facts": [[_fact("b.txt", "1200", quote_b), None]]},
    ]
    correct = _make_correct(d)

    first = ledger_pipeline.record_and_detect(
        copy.deepcopy(extractions), dict(current), ledger_dir=d, model_name="m1",
        now="2026-12-26T10:00:00Z", match_model=None, said={}, correct=correct,
        repo_root=str(repo_root))

    record = {"correction_id": "x1", "actor": "person:liam", "at": "2026-12-26T11:00:00Z",
              "source_id": "b.txt", "value": "1000"}
    with open(os.path.join(d, RECORD_FILE), "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record) + "\n")

    second = ledger_pipeline.record_and_detect(
        copy.deepcopy(extractions), dict(current), ledger_dir=d, model_name="m1",
        now="2026-12-26T12:00:00Z", match_model=None, said={}, correct=correct,
        repo_root=str(repo_root))

    assert field(first, "fact_corrections") == [[None], [None]]

    fc = field(second, "fact_corrections")
    assert len(fc) == 2
    assert fc[0] == [None]
    assert len(fc[1]) == 1
    entry = fc[1][0]
    got = {k: field(entry, k) for k in ("correction_id", "actor", "at", "value")}
    assert got == {"correction_id": "x1", "actor": "person:liam",
                   "at": "2026-12-26T11:00:00Z", "value": "1000"}
    if isinstance(entry, dict):
        assert set(entry) == {"correction_id", "actor", "at", "value"}