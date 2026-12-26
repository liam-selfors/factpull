# hotdocs-criterion: sha256:7ce81d56abc85188865c7426e1b58d5fb9c6b9cc46d0a6d33d93d46ef087781b
import importlib.util
import sys
import types
from pathlib import Path

import conv_modeler


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _load_fp_records():
    gen = next(p for p in Path(conv_modeler.__file__).resolve().parents if p.name == "gen")
    base = gen / "fp-records"
    flat = base / "fp_records.py"
    path = flat if flat.is_file() else base / "fp_records" / "__init__.py"
    existing = sys.modules.get("fp_records")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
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
    found = [b for b in batches if field(b, "entity") == name]
    assert len(found) == 1, name
    return found[0]


def test_ac_cmod_007(tmp_path):
    fp_records = _load_fp_records()

    c1 = _conversation("c1", [_participant("lk@x", "lk@x", "lk@x", None)])
    c2 = _conversation("c2", [_participant("lk@x", "Louise Kitchen", None, "lk")])

    fact = fp_records.fact_from_dict(
        {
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
                "location": {
                    "row": None,
                    "column": None,
                    "pointer": None,
                    "start": 0,
                    "end": 1,
                    "page": None,
                },
                "quote": "L",
                "confidence": 0.9,
            },
        }
    )
    facts = [(fact, None)]

    model, batches = conv_modeler.model_conversations(
        [c1, c2], facts, repo_root=str(tmp_path)
    )
    batches = list(batches)

    participant = _batch(batches, "participant")
    assert [list(r) for r in field(participant, "rows")] == [
        ["lk@x", "Louise Kitchen", "lk@x", "lk"]
    ]

    entity = _batch(batches, "entity")
    assert [list(r) for r in field(entity, "rows")] == [
        ["1", "person", "louise kitchen", "lk@x"]
    ]

    entity_types = field(model, "entity_types")
    person = [e for e in entity_types if field(e, "name") == "person"]
    assert len(person) == 1
    person = person[0]
    fields = {field(f, "name"): f for f in field(person, "fields")}
    assert field(fields["entity_key"], "nullable") is False
    assert field(fields["name"], "nullable") is False
    assert list(field(person, "primary_key")) == ["entity_key"]

    rels = [r for r in field(model, "relationships") if field(r, "name") == "person_entity_key"]
    assert len(rels) == 1
    assert field(rels[0], "nullable") is False