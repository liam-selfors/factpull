# hotdocs-criterion: sha256:1bccc02fc1a84ec28e7ce0791330e82c5e29a0fc43a71880c0d22864128d99da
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


def test_ac_lmod_003_reserved_names_source_ids_and_observation_cells(tmp_path):
    ledger = types.SimpleNamespace(
        runs=[],
        observations=[_observation("p1", True), _observation("p2", None)],
        events=[],
    )
    detection = types.SimpleNamespace(claims=[], values=[], discrepancies=[])

    result = ledger_modeler.model_ledger(
        ledger,
        detection,
        reserved=["extraction_run", "extraction_run_2"],
        repo_root=str(tmp_path),
    )
    model, batches = result

    entity_types = list(field(model, "entity_types"))
    assert entity_types, "model has no entity types"
    assert field(entity_types[0], "name") == "extraction_run_3"

    for et in entity_types:
        assert list(field(et, "source_ids")) == [], field(et, "name")

    relationships = list(field(model, "relationships"))
    matches = [r for r in relationships if field(r, "name") == "observation_run_id"]
    assert len(matches) == 1, [field(r, "name") for r in relationships]
    rel = matches[0]
    assert field(rel, "from_entity") == "observation"
    assert list(field(rel, "from_fields")) == ["run_id"]
    assert field(rel, "to_entity") == "extraction_run_3"
    assert list(field(rel, "to_fields")) == ["run_id"]

    obs_batches = [b for b in batches if field(b, "entity") == "observation"]
    assert len(obs_batches) == 1, [field(b, "entity") for b in batches]
    obs = obs_batches[0]
    columns = list(field(obs, "columns"))
    rows = [list(r) for r in field(obs, "rows")]
    assert len(rows) == 2

    value_idx = columns.index("value")
    confidence_idx = columns.index("confidence")
    id_idx = columns.index("observation_id")

    assert [r[id_idx] for r in rows] == ["p1", "p2"]
    assert [r[value_idx] for r in rows] == ["true", None]
    assert [r[confidence_idx] for r in rows] == ["1.0", "1.0"]