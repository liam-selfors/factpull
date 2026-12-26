# hotdocs-criterion: sha256:81e39101bdcef17a3c8361c04d0a1b6bce1d10294f0a482c1a149112ded3f01e
import ledger_pipeline


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


CLAIM_KEY = "attribute|decision|case material|value"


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
    extraction = {"source_id": "a", "pass_no": 1, "prompt_version": "p", "facts": [[make_fact(), None]]}
    participants = [{"participant_id": "ann@x.com", "display_name": "Ann Lee", "email": "ann@x.com", "handle": None}]
    entities = [{"entity_key": "1", "entity_type": "person", "name": "Jeff Ader", "participant_id": None}]
    tables = [
        {"source_id": "sources/people.csv", "entity": "people", "columns": ["name"], "rows": [["Ader, Jeff"]]},
        {"source_id": "sources/spec.csv", "entity": "spec", "columns": ["item", "choice"],
         "rows": [["case material", "rubber"]]},
    ]
    return extraction, participants, entities, tables


def schema_of(args, kwargs):
    if "schema" in kwargs and isinstance(kwargs["schema"], dict):
        return kwargs["schema"]
    if len(args) >= 3 and isinstance(args[2], dict):
        return args[2]
    for a in list(args) + list(kwargs.values()):
        if isinstance(a, dict) and "properties" in a:
            return a
    return {}


def make_stub(log):
    def stub(*args, **kwargs):
        log.append((args, kwargs))
        props = schema_of(args, kwargs).get("properties", {})
        if "checks" in props:
            return {"checks": [{"n": 1, "verdict": "disagrees", "column": "choice", "confidence": 0.9}]}
        if "groups" in props:
            return {"groups": []}
        if "pairs" in props:
            return {"pairs": []}
        return {k: [] for k in props}
    return stub


def check_calls(log):
    return [(a, k) for a, k in log if "checks" in schema_of(a, k).get("properties", {})]


def prompt_text(args, kwargs):
    parts = [a for a in args if isinstance(a, str)]
    parts += [v for v in kwargs.values() if isinstance(v, str)]
    return "\n".join(parts)


def batch_named(result, name):
    for b in field(result, "batches"):
        if field(b, "entity") == name:
            return b
    raise AssertionError("no batch " + repr(name))


def run(d, with_tables, log):
    extraction, participants, entities, tables = make_inputs()
    kwargs = dict(
        ledger_dir=str(d / "led"), model_name="m", now="2026-12-12T10:00:00Z",
        match_model="m", call=make_stub(log), cache_dir=str(d / "llm"),
        participants=participants, entities=entities,
    )
    if with_tables:
        kwargs["tables"] = tables
    return ledger_pipeline.record_and_detect([extraction], {"a": "ha"}, **kwargs)


def test_ac_lpipe_006(tmp_path):
    d = tmp_path / "first"
    d.mkdir()
    log = []
    result = run(d, True, log)

    assert field(result, "parties") == 2
    assert field(result, "open") == 1
    assert dict(field(result, "open_by_kind")) == {"cross_source": 1}

    checks = check_calls(log)
    assert len(checks) == 1
    assert '(said: "plastic")' in prompt_text(*checks[0])

    model = field(result, "model")
    names = [field(e, "name") for e in field(model, "entity_types")]
    assert names[-2:] == ["party", "party_member"]

    batch = batch_named(result, "discrepancy")
    columns = list(field(batch, "columns"))
    rows = list(field(batch, "rows"))
    assert len(rows) == 1
    row = rows[0]
    assert row[columns.index("kind")] == "cross_source"
    assert row[columns.index("claim_key")] == CLAIM_KEY

    d2 = tmp_path / "second"
    d2.mkdir()
    log2 = []
    result2 = run(d2, False, log2)
    assert field(result2, "parties") == 2
    party_batch = batch_named(result2, "party")
    pcols = list(field(party_batch, "columns"))
    party_names = sorted(r[pcols.index("name")] for r in field(party_batch, "rows"))
    assert party_names == ["Ann Lee", "Jeff Ader"]
    assert field(result2, "open") == 0
    assert check_calls(log2) == []