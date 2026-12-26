# hotdocs-criterion: sha256:aa965f5131104db6180714eb4ea9ea07e21588c5ccd4a5dda9cd8025672fcf3d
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


def _fp_records():
    gen = next(p for p in Path(conv_modeler.__file__).resolve().parents if p.name == "gen")
    base = gen / "fp-records"
    path = base / "fp_records.py" if (base / "fp_records.py").is_file() else base / "fp_records" / "__init__.py"
    existing = sys.modules.get("fp_records")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fp_records")


def _batch(batches, name):
    found = [b for b in batches if field(b, "entity") == name]
    assert len(found) == 1, "expected one batch for " + repr(name)
    return found[0]


def test_ac_cmod_007_participant_merge_and_person_link(tmp_path):
    fp = _fp_records()

    c1 = types.SimpleNamespace(
        conversation_id="c1",
        source_id="s",
        medium="email",
        title=None,
        started_at=None,
        participants=[
            types.SimpleNamespace(participant_id="lk@x", display_name="lk@x", email="lk@x", handle=None),
        ],
        messages=[],
    )
    c2 = types.SimpleNamespace(
        conversation_id="c2",
        source_id="s",
        medium="email",
        title=None,
        started_at=None,
        participants=[
            types.SimpleNamespace(participant_id="lk@x", display_name="Louise Kitchen", email=None, handle="lk"),
        ],
        messages=[],
    )

    fact = fp.Fact(
        kind="entity",
        entity_type="person",
        entity_name="louise kitchen",
        evidence=fp.Evidence(
            source_id="s",
            location=fp.Location(start=0, end=1),
            quote="L",
            confidence=0.9,
        ),
    )
    facts = [(fact, None)]

    model, batches = conv_modeler.model_conversations([c1, c2], facts, repo_root=str(tmp_path))
    batches = list(batches)

    participant = _batch(batches, "participant")
    assert [list(r) for r in field(participant, "rows")] == [["lk@x", "Louise Kitchen", "lk@x", "lk"]]

    entity = _batch(batches, "entity")
    assert [list(r) for r in field(entity, "rows")] == [["1", "person", "louise kitchen", "lk@x"]]

    entity_types = list(field(model, "entity_types"))
    persons = [et for et in entity_types if field(et, "name") == "person"]
    assert len(persons) == 1
    person = persons[0]
    fields_by_name = {field(f, "name"): f for f in field(person, "fields")}
    assert "entity_key" in fields_by_name
    assert "name" in fields_by_name
    assert field(fields_by_name["entity_key"], "nullable") is False
    assert field(fields_by_name["name"], "nullable") is False
    assert list(field(person, "primary_key")) == ["entity_key"]

    rels = [r for r in field(model, "relationships") if field(r, "name") == "person_entity_key"]
    assert len(rels) == 1
    assert field(rels[0], "nullable") is False