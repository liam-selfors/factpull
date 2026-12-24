# hotdocs-criterion: sha256:b0a554de1b27e3bdb57e9139a7d6371dad7931e2d528f220b216d9f363e057f1
import json
import os

import ledger_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_fact():
    return {
        "kind": "attribute",
        "entity_type": "decision",
        "entity_name": "Case material",
        "attribute": "value",
        "value": "plastic",
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": "a",
            "location": {"start": 0, "end": 7},
            "quote": "plastic",
            "confidence": 0.9,
        },
    }


def make_inputs():
    extraction = {
        "source_id": "a",
        "pass_no": 1,
        "prompt_version": "p",
        "facts": [[make_fact(), None]],
    }
    participants = [
        {"participant_id": "ann@x.com", "display_name": "Ann Lee", "email": "ann@x.com", "handle": None}
    ]
    entities = [
        {"entity_key": "1", "entity_type": "person", "name": "Jeff Ader", "participant_id": None}
    ]
    tables = [
        {"source_id": "sources/people.csv", "entity": "people", "columns": ["name"], "rows": [["Ader, Jeff"]]},
        {
            "source_id": "sources/spec.csv",
            "entity": "spec",
            "columns": ["item", "choice"],
            "rows": [["case material", "rubber"]],
        },
    ]
    return extraction, participants, entities, tables


def make_stub(log_path):
    def stub(prompt, lines, schema, **kwargs):
        props = (schema or {}).get("properties", {}) if isinstance(schema, dict) else {}
        kind = None
        for name in ("groups", "pairs", "checks", "judgments"):
            if name in props:
                kind = name
                break
        with open(log_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"kind": kind, "prompt": prompt, "lines": lines}, ensure_ascii=False) + "\n")
        if kind == "groups":
            return {"groups": []}
        if kind == "pairs":
            return {"pairs": []}
        if kind == "checks":
            return {"checks": [{"n": 1, "verdict": "disagrees", "column": "choice", "confidence": 0.9}]}
        if kind == "judgments":
            return {"judgments": []}
        return {}

    return stub


def read_log(log_path):
    if not os.path.exists(log_path):
        return []
    with open(log_path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def text_of(entry):
    parts = []
    for key in ("prompt", "lines"):
        v = entry.get(key)
        parts.append(v if isinstance(v, str) else json.dumps(v, ensure_ascii=False))
    return "\n".join(parts)


def batch_named(batches, name):
    found = [b for b in batches if field(b, "entity") == name]
    assert len(found) == 1, [field(b, "entity") for b in batches]
    return found[0]


def test_ac_lpipe_006(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)

    # With tables
    d = tmp_path / "with"
    d.mkdir()
    log_path = str(d / "calls.log")
    extraction, participants, entities, tables = make_inputs()
    result = ledger_pipeline.record_and_detect(
        [extraction],
        {"a": "ha"},
        ledger_dir=str(d / "led"),
        model_name="m",
        now="2026-12-12T10:00:00Z",
        match_model="m",
        call=make_stub(log_path),
        cache_dir=str(d / "llm"),
        participants=participants,
        entities=entities,
        tables=tables,
    )

    assert field(result, "parties") == 2
    assert field(result, "open") == 1
    assert dict(field(result, "open_by_kind")) == {"cross_source": 1}

    calls = read_log(log_path)
    checks = [c for c in calls if c["kind"] == "checks"]
    assert len(checks) == 1
    assert '(said: "plastic")' in text_of(checks[0])

    model = field(result, "model")
    entity_types = field(model, "entity_types")
    names = [field(e, "name") for e in entity_types]
    assert names[-2:] == ["party", "party_member"]

    disc = batch_named(field(result, "batches"), "discrepancy")
    columns = list(field(disc, "columns"))
    rows = list(field(disc, "rows"))
    assert len(rows) == 1
    row = rows[0]
    assert row[columns.index("kind")] == "cross_source"
    assert row[columns.index("claim_key")] == "attribute|decision|case material|value"

    # Without tables, in a fresh directory
    d2 = tmp_path / "without"
    d2.mkdir()
    log_path2 = str(d2 / "calls.log")
    extraction, participants, entities, _tables = make_inputs()
    result2 = ledger_pipeline.record_and_detect(
        [extraction],
        {"a": "ha"},
        ledger_dir=str(d2 / "led"),
        model_name="m",
        now="2026-12-12T10:00:00Z",
        match_model="m",
        call=make_stub(log_path2),
        cache_dir=str(d2 / "llm"),
        participants=participants,
        entities=entities,
    )

    assert field(result2, "parties") == 2
    assert field(result2, "open") == 0
    calls2 = read_log(log_path2)
    assert not [c for c in calls2 if c["kind"] == "checks"]

    party_batch = batch_named(field(result2, "batches"), "party")
    pcols = list(field(party_batch, "columns"))
    party_names = sorted(r[pcols.index("name")] for r in field(party_batch, "rows"))
    assert party_names == ["Ann Lee", "Jeff Ader"]