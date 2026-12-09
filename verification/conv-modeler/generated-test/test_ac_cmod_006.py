# hotdocs-criterion: sha256:678076c874cee5e5e6136a57e1c725038777598e6722db2eaaa9a17b15e1af1e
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


def _tool_root():
    gen = next(p for p in Path(conv_modeler.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def _load_fp_records(repo_root):
    base = Path(repo_root) / "gen" / "fp-records"
    flat = base / "fp_records.py"
    path = flat if flat.is_file() else base / "fp_records" / "__init__.py"
    existing = sys.modules.get("fp_records")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fp_records")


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


def _batch(batches, entity):
    found = [b for b in batches if field(b, "entity") == entity]
    assert len(found) == 1, "expected exactly one batch for " + repr(entity)
    return found[0]


def _entity_type(model, name):
    found = [e for e in field(model, "entity_types") if field(e, "name") == name]
    assert len(found) == 1, "expected exactly one entity type " + repr(name)
    return found[0]


def _rows(batch):
    return [list(r) for r in field(batch, "rows")]


def test_ac_cmod_006_rows_participants_and_typed_tables():
    repo_root = str(_tool_root())
    fp = _load_fp_records(repo_root)

    c1 = types.SimpleNamespace(
        conversation_id="c1",
        source_id="s",
        medium="email",
        title="T",
        started_at=None,
        participants=[_participant("a@x", "A"), _participant("a@x", "A"), _participant("b@x", "B")],
        messages=[_message("m1", "a@x"), _message("m2", "z@x")],
    )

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

    facts = [
        (make_fact("risk", "R1", "Due Date", "May"), "m1"),
        (make_fact("risk", "R1", "due_date", "June"), "m1"),
        (make_fact("risk", "R2", "Severity", "high"), "m1"),
        (make_fact("action_item", "A1", "Owner", "Bo"), "m1"),
        (make_fact("risk", "r1", "Due Date", "July"), "m1"),
    ]

    model, batches = conv_modeler.model_conversations([c1], facts, repo_root=repo_root)

    cp = _batch(batches, "conversation_participant")
    assert _rows(cp) == [["c1", "a@x"], ["c1", "b@x"], ["c1", "z@x"]]

    participant = _batch(batches, "participant")
    assert _rows(participant) == [
        ["a@x", "A", None, None],
        ["b@x", "B", None, None],
        ["z@x", "z@x", None, None],
    ]

    risk = _batch(batches, "risk")
    risk_fields = ["entity_key", "name", "due_date", "due_date_2", "severity"]
    assert list(field(risk, "columns")) == risk_fields
    assert [field(f, "name") for f in field(_entity_type(model, "risk"), "fields")] == risk_fields
    assert _rows(risk) == [
        ["1", "R1", "May", "June", None],
        ["2", "R2", None, None, "high"],
    ]

    action = _batch(batches, "action_item")
    action_fields = ["entity_key", "name", "owner"]
    assert list(field(action, "columns")) == action_fields
    assert [field(f, "name") for f in field(_entity_type(model, "action_item"), "fields")] == action_fields
    assert _rows(action) == [["3", "A1", "Bo"]]