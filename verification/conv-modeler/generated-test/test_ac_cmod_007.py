# hotdocs-criterion: sha256:b70f99199938369075ce6f8732ff4902d1777ab7940660db5a28deec8fa0e0ba
import importlib.util
import sys
import types
from pathlib import Path

import conv_modeler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(p for p in Path(conv_modeler.__file__).resolve().parents if p.name == "gen")


def _fp_records():
    base = _gen_dir() / "fp-records"
    path = base / "fp_records.py"
    if not path.is_file():
        path = base / "fp_records" / "__init__.py"
    existing = sys.modules.get("fp_records")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fp_records")


def _participant(pid, display_name, email, handle):
    return types.SimpleNamespace(
        participant_id=pid, display_name=display_name, email=email, handle=handle
    )


def _conversation(cid, participants):
    return types.SimpleNamespace(
        conversation_id=cid,
        source_id="s",
        medium="email",
        title=None,
        started_at=None,
        participants=participants,
        messages=[],
    )


def _batch(batches, name):
    matches = [b for b in batches if field(b, "entity") == name]
    assert len(matches) == 1, name
    return matches[0]


def _rows(batch):
    return [list(r) for r in field(batch, "rows")]


def test_ac_cmod_007_person_linked_to_participant_and_typed_table_shape():
    fp_records = _fp_records()
    repo_root = str(_gen_dir().parent)

    c1 = _conversation("c1", [_participant("lk@x", "lk@x", "lk@x", None)])
    c2 = _conversation("c2", [_participant("lk@x", "Louise Kitchen", None, "lk")])

    fact = fp_records.fact_from_dict({
        "kind": "entity",
        "entity_type": "person",
        "entity_name": "louise kitchen",
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": "s",
            "location": {"row": None, "column": None, "pointer": None,
                         "start": 0, "end": 1, "page": None},
            "quote": "L",
            "confidence": 0.9,
        },
    })
    facts = [(fact, None)]

    model, batches = conv_modeler.model_conversations([c1, c2], facts, repo_root=repo_root)

    assert _rows(_batch(batches, "participant")) == [["lk@x", "Louise Kitchen", "lk@x", "lk"]]
    assert _rows(_batch(batches, "entity")) == [["1", "person", "louise kitchen", "lk@x"]]

    persons = [e for e in field(model, "entity_types") if field(e, "name") == "person"]
    assert len(persons) == 1
    person = persons[0]
    fields_by_name = {field(f, "name"): f for f in field(person, "fields")}
    assert field(fields_by_name["entity_key"], "nullable") is False
    assert field(fields_by_name["name"], "nullable") is False
    assert list(field(person, "primary_key")) == ["entity_key"]

    rels = [r for r in field(model, "relationships") if field(r, "name") == "person_entity_key"]
    assert len(rels) == 1
    assert field(rels[0], "nullable") is False