# hotdocs-criterion: sha256:e5b272963811e0d1a58512299fc25948117c4448cf16cdd068d1a22202314c99
import importlib.util
import os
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


def _tool_root():
    gen = next(p for p in Path(conv_modeler.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def _dep_path(repo_root, slug, module_name):
    base = Path(repo_root) / "gen" / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    return base / module_name / "__init__.py"


def _fp_records(repo_root):
    path = _dep_path(repo_root, "fp-records", "fp_records")
    existing = sys.modules.get("fp_records")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "fp_records")


def _rows(batch):
    return [list(r) for r in field(batch, "rows")]


def _batch(batches, name):
    matches = [b for b in batches if field(b, "entity") == name]
    assert len(matches) == 1, name
    return matches[0]


def _entity_type(model, name):
    matches = [e for e in field(model, "entity_types") if field(e, "name") == name]
    assert len(matches) == 1, name
    return matches[0]


def test_ac_cmod_006_rows_participants_and_typed_tables():
    repo_root = str(_tool_root())
    fp = _fp_records(repo_root)

    def make_fact(entity_type, entity_name, attribute, value):
        evidence = fp.Evidence(
            source_id="s",
            location=fp.Location(start=0, end=1),
            quote="t",
            confidence=0.9,
        )
        return fp.Fact(
            kind="attribute",
            entity_type=entity_type,
            entity_name=entity_name,
            attribute=attribute,
            value=value,
            value_type="string",
            evidence=evidence,
        )

    def participant(pid, name):
        return types.SimpleNamespace(participant_id=pid, display_name=name, email=None, handle=None)

    def message(mid, sender):
        return types.SimpleNamespace(
            message_id=mid,
            sender=sender,
            sent_at=None,
            start_seconds=None,
            end_seconds=None,
            reply_to=None,
            location=None,
            text="t",
        )

    c1 = types.SimpleNamespace(
        conversation_id="c1",
        source_id="s",
        medium="email",
        title="T",
        started_at=None,
        participants=[participant("a@x", "A"), participant("a@x", "A"), participant("b@x", "B")],
        messages=[message("m1", "a@x"), message("m2", "z@x")],
    )

    facts = [
        (make_fact("risk", "R1", "Due Date", "May"), "m1"),
        (make_fact("risk", "R1", "due_date", "June"), "m1"),
        (make_fact("risk", "R2", "Severity", "high"), "m1"),
        (make_fact("action_item", "A1", "Owner", "Bo"), "m1"),
        (make_fact("risk", "r1", "Due Date", "July"), "m1"),
    ]

    model, batches = conv_modeler.model_conversations([c1], facts, repo_root=repo_root)

    assert _rows(_batch(batches, "conversation_participant")) == [
        ["c1", "a@x"],
        ["c1", "b@x"],
        ["c1", "z@x"],
    ]

    assert _rows(_batch(batches, "participant")) == [
        ["a@x", "A", None, None],
        ["b@x", "B", None, None],
        ["z@x", "z@x", None, None],
    ]

    risk_type = _entity_type(model, "risk")
    assert [field(f, "name") for f in field(risk_type, "fields")] == [
        "entity_key",
        "name",
        "due_date",
        "due_date_2",
        "severity",
    ]
    risk_batch = _batch(batches, "risk")
    assert list(field(risk_batch, "columns")) == [
        "entity_key",
        "name",
        "due_date",
        "due_date_2",
        "severity",
    ]
    assert _rows(risk_batch) == [
        ["1", "R1", "May", "June", None],
        ["2", "R2", None, None, "high"],
    ]

    action_type = _entity_type(model, "action_item")
    assert [field(f, "name") for f in field(action_type, "fields")] == [
        "entity_key",
        "name",
        "owner",
    ]
    action_batch = _batch(batches, "action_item")
    assert list(field(action_batch, "columns")) == ["entity_key", "name", "owner"]
    assert _rows(action_batch) == [["3", "A1", "Bo"]]