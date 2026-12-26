# hotdocs-criterion: sha256:1600214fd06880e1ba90bf0f907be8c307a0f0d93b63fdfafa0d072fe22268c1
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

    result = ledger_modeler.model_ledger(
        ledger, detection, reserved=["extraction_run", "extraction_run_2"]
    )
    model, batches = result[0], result[1]

    entity_types = list(field(model, "entity_types"))
    assert entity_types, "model has no entity types"
    assert field(entity_types[0], "name") == "extraction_run_3"
    for et in entity_types:
        assert list(field(et, "source_ids")) == [], field(et, "name")

    relationships = list(field(model, "relationships"))
    rel = [r for r in relationships if field(r, "name") == "observation_run_id"]
    assert len(rel) == 1, [field(r, "name") for r in relationships]
    rel = rel[0]
    assert field(rel, "to_entity") == "extraction_run_3"
    assert list(field(rel, "to_fields")) == ["run_id"]
    assert list(field(rel, "from_fields")) == ["run_id"]

    obs_batches = [b for b in batches if field(b, "entity") == "observation"]
    assert len(obs_batches) == 1, [field(b, "entity") for b in batches]
    obs = obs_batches[0]
    columns = list(field(obs, "columns"))
    rows = [list(r) for r in field(obs, "rows")]
    assert len(rows) == 2
    vi = columns.index("value")
    ci = columns.index("confidence")
    assert rows[0][vi] == "true"
    assert rows[1][vi] is None
    assert rows[0][ci] == "1.0"
    assert rows[1][ci] == "1.0"