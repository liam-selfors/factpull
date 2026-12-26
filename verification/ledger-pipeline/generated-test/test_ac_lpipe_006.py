# hotdocs-criterion: sha256:47b7a7f3d7575bec5e4f56722bae3830aa0deab032de6f8666d0a0470c6c2356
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


def make_stub(log):
    def stub(*args, **kwargs):
        log.append((args, kwargs))
        schema = args[2] if len(args) > 2 else kwargs.get("schema")
        props = (schema or {}).get("properties", {}) if isinstance(schema, dict) else {}
        if "groups" in props:
            return {"groups": []}
        if "pairs" in props:
            return {"pairs": []}
        if "checks" in props:
            return {"checks": [{"n": 1, "verdict": "disagrees", "column": "choice", "confidence": 0.9}]}
        if "judgments" in props:
            return {"judgments": []}
        return {}
    return stub


def schema_of(entry):
    args, kwargs = entry
    return args[2] if len(args) > 2 else kwargs.get("schema")


def is_checks(entry):
    schema = schema_of(entry)
    return isinstance(schema, dict) and "checks" in schema.get("properties", {})


def text_of(entry):
    args, kwargs = entry
    parts = [a for a in args if isinstance(a, str)]
    parts += [v for v in kwargs.values() if isinstance(v, str)]
    return "\n".join(parts)


PARTICIPANTS = [{"participant_id": "ann@x.com", "display_name": "Ann Lee", "email": "ann@x.com", "handle": None}]
ENTITIES = [{"entity_key": "1", "entity_type": "person", "name": "Jeff Ader", "participant_id": None}]
TABLES = [
    {"source_id": "sources/people.csv", "entity": "people", "columns": ["name"], "rows": [["Ader, Jeff"]]},
    {"source_id": "sources/spec.csv", "entity": "spec", "columns": ["item", "choice"],
     "rows": [["case material", "rubber"]]},
]


def run(d, log, tables):
    extraction = {"source_id": "a", "pass_no": 1, "prompt_version": "p", "facts": [[make_fact(), None]]}
    kwargs = dict(
        ledger_dir=str(d / "led"), model_name="m", now="2026-12-12T10:00:00Z",
        match_model="m", call=make_stub(log), cache_dir=str(d / "llm"),
        participants=PARTICIPANTS, entities=ENTITIES,
    )
    if tables is not None:
        kwargs["tables"] = tables
    return ledger_pipeline.record_and_detect([extraction], {"a": "ha"}, **kwargs)


def find_batch(batches, entity):
    found = [b for b in batches if field(b, "entity") == entity]
    assert len(found) == 1
    return found[0]


def test_ac_lpipe_006(tmp_path):
    d1 = tmp_path / "one"
    d1.mkdir()
    log = []
    result = run(d1, log, TABLES)

    assert field(result, "parties") == 2
    assert field(result, "open") == 1
    assert dict(field(result, "open_by_kind")) == {"cross_source": 1}

    checks = [e for e in log if is_checks(e)]
    assert len(checks) == 1
    assert '(said: "plastic")' in text_of(checks[0])

    model = field(result, "model")
    names = [field(et, "name") for et in field(model, "entity_types")]
    assert names[-2:] == ["party", "party_member"]

    batch = find_batch(field(result, "batches"), "discrepancy")
    columns = list(field(batch, "columns"))
    rows = list(field(batch, "rows"))
    assert len(rows) == 1
    row = rows[0]
    assert row[columns.index("kind")] == "cross_source"
    assert row[columns.index("claim_key")] == "attribute|decision|case material|value"

    d2 = tmp_path / "two"
    d2.mkdir()
    log2 = []
    result2 = run(d2, log2, None)

    assert field(result2, "parties") == 2
    assert field(result2, "open") == 0
    assert not [e for e in log2 if is_checks(e)]

    party_batch = find_batch(field(result2, "batches"), "party")
    pcols = list(field(party_batch, "columns"))
    pnames = sorted(r[pcols.index("name")] for r in field(party_batch, "rows"))
    assert pnames == ["Ann Lee", "Jeff Ader"]