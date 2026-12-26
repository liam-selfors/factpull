# hotdocs-criterion: sha256:9c98dfbf0840925559697bb6e2c966de76a3267115b11e339f9770f7ab5b0c7c
import types

import ledger_modeler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_fact(value):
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


def make_observation(observation_id, value):
    return {
        "observation_id": observation_id,
        "run_id": "r",
        "claim_key": "a|f",
        "message_id": None,
        "fact": make_fact(value),
    }


def test_ac_lmod_003_reserved_names_and_observation_cells():
    ledger = types.SimpleNamespace(
        runs=[],
        observations=[make_observation("p1", True), make_observation("p2", None)],
        events=[],
    )
    detection = types.SimpleNamespace(claims=[], values=[], discrepancies=[])

    model, batches = ledger_modeler.model_ledger(
        ledger, detection, reserved=["extraction_run", "extraction_run_2"]
    )

    entity_types = list(field(model, "entity_types"))
    assert entity_types, "model has no entity types"
    assert field(entity_types[0], "name") == "extraction_run_3"
    for et in entity_types:
        assert list(field(et, "source_ids")) == []

    relationships = list(field(model, "relationships"))
    rel = [r for r in relationships if field(r, "name") == "observation_run_id"]
    assert len(rel) == 1
    rel = rel[0]
    assert field(rel, "to_entity") == "extraction_run_3"
    assert list(field(rel, "to_fields")) == ["run_id"]

    batches = list(batches)
    obs_batches = [b for b in batches if field(b, "entity") == "observation"]
    assert len(obs_batches) == 1
    obs = obs_batches[0]
    columns = list(field(obs, "columns"))
    rows = [list(r) for r in field(obs, "rows")]
    assert len(rows) == 2

    value_idx = columns.index("value")
    confidence_idx = columns.index("confidence")
    assert [r[value_idx] for r in rows] == ["true", None]
    assert [r[confidence_idx] for r in rows] == ["1.0", "1.0"]