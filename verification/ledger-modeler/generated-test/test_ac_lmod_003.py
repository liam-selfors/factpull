# hotdocs-criterion: sha256:14a361bd9c2d06fdb9e2a4e32e4508d2ecf7fcbc0943744e1ab0b7941dcbca3c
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


def test_ac_lmod_003_reserved_names_and_observation_cells(tmp_path):
    ledger = types.SimpleNamespace(
        runs=[],
        observations=[_observation("p1", True), _observation("p2", None)],
        events=[],
    )
    detection = types.SimpleNamespace(claims=[], values=[], discrepancies=[])

    model, batches = ledger_modeler.model_ledger(
        ledger,
        detection,
        reserved=["extraction_run", "extraction_run_2"],
        repo_root=str(tmp_path),
    )

    entity_types = list(field(model, "entity_types"))
    assert len(entity_types) > 0
    assert field(entity_types[0], "name") == "extraction_run_3"
    for et in entity_types:
        assert list(field(et, "source_ids")) == []

    relationships = list(field(model, "relationships"))
    matching = [r for r in relationships if field(r, "name") == "observation_run_id"]
    assert len(matching) == 1
    rel = matching[0]
    assert field(rel, "to_entity") == "extraction_run_3"
    assert list(field(rel, "to_fields")) == ["run_id"]
    assert list(field(rel, "from_fields")) == ["run_id"]

    observation_name = field(entity_types[1], "name")
    assert field(rel, "from_entity") == observation_name

    obs_batches = [b for b in batches if field(b, "entity") == observation_name]
    assert len(obs_batches) == 1
    obs_batch = obs_batches[0]
    columns = list(field(obs_batch, "columns"))
    rows = [list(r) for r in field(obs_batch, "rows")]
    assert len(rows) == 2

    value_idx = columns.index("value")
    confidence_idx = columns.index("confidence")
    id_idx = columns.index("observation_id")

    assert [row[id_idx] for row in rows] == ["p1", "p2"]
    assert [row[value_idx] for row in rows] == ["true", None]
    assert [row[confidence_idx] for row in rows] == ["1.0", "1.0"]