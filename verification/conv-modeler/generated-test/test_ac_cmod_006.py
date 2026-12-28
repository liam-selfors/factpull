# hotdocs-criterion: sha256:4d744d405a1d4bf8f7826a5865efdc864c16e1fa5d1a7625cfde133eb416eefe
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
    gen = _gen_dir()
    base = gen / "fp-records"
    flat = base / "fp_records.py"
    path = flat if flat.is_file() else base / "fp_records" / "__init__.py"
    existing = sys.modules.get("fp_records")
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f and Path(f).resolve() == path.resolve():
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


def _batch(batches, name):
    found = [b for b in batches if field(b, "entity") == name]
    assert len(found) == 1, "expected one batch named " + repr(name)
    return found[0]


def _rows(batch):
    return [list(r) for r in field(batch, "rows")]


def _entity_type(model, name):
    found = [e for e in field(model, "entity_types") if field(e, "name") == name]
    assert len(found) == 1, "expected one entity type named " + repr(name)
    return found[0]


def test_ac_cmod_006():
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

    cp = _batch(batches, "conversation_participant")
    assert _rows(cp) == [["c1", "a@x"], ["c1", "b@x"], ["c1", "z@x"]]

    participant = _batch(batches, "participant")
    assert _rows(participant) == [
        ["a@x", "A", None, None],
        ["b@x", "B", None, None],
        ["z@x", "z@x", None, None],
    ]

    risk_fields = ["entity_key", "name", "due_date", "due_date_2", "severity"]
    risk_type = _entity_type(model, "risk")
    assert [field(f, "name") for f in field(risk_type, "fields")] == risk_fields
    risk = _batch(batches, "risk")
    assert list(field(risk, "columns")) == risk_fields
    assert _rows(risk) == [
        ["1", "R1", "July", "June", None],
        ["2", "R2", None, None, "high"],
    ]

    ai_fields = ["entity_key", "name", "owner"]
    ai_type = _entity_type(model, "action_item")
    assert [field(f, "name") for f in field(ai_type, "fields")] == ai_fields
    ai = _batch(batches, "action_item")
    assert list(field(ai, "columns")) == ai_fields
    assert _rows(ai) == [["3", "A1", "Bo"]]