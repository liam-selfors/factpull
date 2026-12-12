# hotdocs-criterion: sha256:85dcb545cda044f5a423413845b350ff9dcae494b086c57c34652709eb046c52
import types

import ledger_modeler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _fact(value):
    return {
        "kind": "attribute",
        "entity_type": "feature",
        "entity_name": "Backlight",
        "attribute": "enabled",
        "value": value,
        "value_type": "boolean",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": "s",
            "location": {
                "row": None,
                "column": None,
                "pointer": None,
                "start": 0,
                "end": 2,
                "page": None,
            },
            "quote": "on",
            "confidence": 1.0,
        },
    }


def _observation(observation_id, value):
    return {
        "observation_id": observation_id,
        "run_id": "r",
        "claim_key": "a|f",
        "message_id": None,
        "fact": _fact(value),
    }


def test_ac_lmod_003_reserved_names_and_observation_cells():
    ledger = types.SimpleNamespace(
        runs=[],
        observations=[_observation("p1", True), _observation("p2", None)],
        events=[],
    )
    detection = types.SimpleNamespace(claims=[], values=[], discrepancies=[])

    model, batches = ledger_modeler.model_ledger(
        ledger, detection, reserved=["extraction_run", "extraction_run_2"]
    )

    entity_types = list(field(model, "entity_types"))
    assert entity_types, "expected entity types"
    assert field(entity_types[0], "name") == "extraction_run_3"
    for et in entity_types:
        assert list(field(et, "source_ids")) == [], field(et, "name")

    relationships = list(field(model, "relationships"))
    rel = next(r for r in relationships if field(r, "name") == "observation_run_id")
    assert field(rel, "from_entity") == "observation"
    assert list(field(rel, "from_fields")) == ["run_id"]
    assert field(rel, "to_entity") == "extraction_run_3"
    assert list(field(rel, "to_fields")) == ["run_id"]

    obs_batch = next(b for b in batches if field(b, "entity") == "observation")
    columns = list(field(obs_batch, "columns"))
    rows = [list(r) for r in field(obs_batch, "rows")]
    assert len(rows) == 2
    vi = columns.index("value")
    ci = columns.index("confidence")
    oi = columns.index("observation_id")
    assert [r[oi] for r in rows] == ["p1", "p2"]
    assert [r[vi] for r in rows] == ["true", None]
    assert [r[ci] for r in rows] == ["1.0", "1.0"]