# hotdocs-criterion: sha256:ad7b157b6cae8f766cc41b7b4eac3fae7b755358f8d08efdad61e7bd13bddb9c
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


def _load_dependency(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _participant(pid, name):
    return types.SimpleNamespace(participant_id=pid, display_name=name, email=None, handle=None)


def _message(mid, sender):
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


def _fact(fp, entity_type, entity_name, attribute, value):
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


def _batch(batches, entity):
    found = [b for b in batches if field(b, "entity") == entity]
    assert len(found) == 1, [field(b, "entity") for b in batches]
    return found[0]


def _rows(batch):
    return [list(r) for r in field(batch, "rows")]


def test_ac_cmod_006_rows_entities_participants_and_typed_tables():
    repo_root = str(_gen_dir().parent)
    fp = _load_dependency("fp-records")

    c1 = types.SimpleNamespace(
        conversation_id="c1",
        source_id="s",
        medium="email",
        title="T",
        started_at=None,
        participants=[
            _participant("a@x", "A"),
            _participant("a@x", "A"),
            _participant("b@x", "B"),
        ],
        messages=[_message("m1", "a@x"), _message("m2", "z@x")],
    )

    facts = [
        (_fact(fp, "risk", "R1", "Due Date", "May"), "m1"),
        (_fact(fp, "risk", "R1", "due_date", "June"), "m1"),
        (_fact(fp, "risk", "R2", "Severity", "high"), "m1"),
        (_fact(fp, "action_item", "A1", "Owner", "Bo"), "m1"),
        (_fact(fp, "risk", "r1", "Due Date", "July"), "m1"),
    ]

    result = conv_modeler.model_conversations([c1], facts, repo_root=repo_root)
    model, batches = result
    batches = list(batches)

    cp = _batch(batches, "conversation_participant")
    assert _rows(cp) == [["c1", "a@x"], ["c1", "b@x"], ["c1", "z@x"]]

    participant = _batch(batches, "participant")
    assert _rows(participant) == [
        ["a@x", "A", None, None],
        ["b@x", "B", None, None],
        ["z@x", "z@x", None, None],
    ]

    risk = _batch(batches, "risk")
    assert list(field(risk, "columns")) == ["entity_key", "name", "due_date", "due_date_2", "severity"]
    assert _rows(risk) == [
        ["1", "R1", "July", "June", None],
        ["2", "R2", None, None, "high"],
    ]

    action_item = _batch(batches, "action_item")
    assert list(field(action_item, "columns")) == ["entity_key", "name", "owner"]
    assert _rows(action_item) == [["3", "A1", "Bo"]]

    entity_types = {field(et, "name"): et for et in field(model, "entity_types")}
    assert [field(f, "name") for f in field(entity_types["risk"], "fields")] == [
        "entity_key", "name", "due_date", "due_date_2", "severity",
    ]
    assert [field(f, "name") for f in field(entity_types["action_item"], "fields")] == [
        "entity_key", "name", "owner",
    ]