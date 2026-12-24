# hotdocs-criterion: sha256:db157c24d1ec972cf6e4d0867027a1127b1ff6e3d5d3575363b09e227766d8c2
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


def _gen_dir():
    return next(p for p in Path(conv_modeler.__file__).resolve().parents if p.name == "gen")


def _load_fp_records():
    base = _gen_dir() / "fp-records"
    flat = base / "fp_records.py"
    path = flat if flat.is_file() else base / "fp_records" / "__init__.py"
    existing = sys.modules.get("fp_records")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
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


def _fact(fp, entity_type, name, attribute, value):
    evidence = fp.Evidence(
        source_id="s",
        location=fp.Location(start=0, end=1),
        quote="t",
        confidence=0.9,
    )
    return fp.Fact(
        kind="attribute",
        entity_type=entity_type,
        entity_name=name,
        attribute=attribute,
        value=value,
        value_type="string",
        evidence=evidence,
    )


def _batch(batches, name):
    found = [b for b in batches if field(b, "entity") == name]
    assert len(found) == 1, name
    return found[0]


def _rows(batch):
    return [list(r) for r in field(batch, "rows")]


def _model_fields(model, name):
    ets = [e for e in field(model, "entity_types") if field(e, "name") == name]
    assert len(ets) == 1, name
    return [field(f, "name") for f in field(ets[0], "fields")]


def test_ac_cmod_006_rows_entities_and_typed_tables():
    fp = _load_fp_records()
    repo_root = str(_gen_dir().parent)

    c1 = types.SimpleNamespace(
        conversation_id="c1",
        source_id="s",
        medium="email",
        title="T",
        started_at=None,
        participants=[_participant("a@x", "A"), _participant("a@x", "A"), _participant("b@x", "B")],
        messages=[_message("m1", "a@x"), _message("m2", "z@x")],
    )

    facts = [
        (_fact(fp, "risk", "R1", "Due Date", "May"), "m1"),
        (_fact(fp, "risk", "R1", "due_date", "June"), "m1"),
        (_fact(fp, "risk", "R2", "Severity", "high"), "m1"),
        (_fact(fp, "action_item", "A1", "Owner", "Bo"), "m1"),
        (_fact(fp, "risk", "r1", "Due Date", "July"), "m1"),
    ]

    model, batches = conv_modeler.model_conversations([c1], facts, repo_root=repo_root)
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
    assert _model_fields(model, "risk") == ["entity_key", "name", "due_date", "due_date_2", "severity"]
    assert _rows(risk) == [
        ["1", "R1", "July", "June", None],
        ["2", "R2", None, None, "high"],
    ]

    action = _batch(batches, "action_item")
    assert list(field(action, "columns")) == ["entity_key", "name", "owner"]
    assert _model_fields(model, "action_item") == ["entity_key", "name", "owner"]
    assert _rows(action) == [["3", "A1", "Bo"]]