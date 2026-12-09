# hotdocs-criterion: sha256:a942db7f6207ef06e53e74f253cb353bb9f7daeb153450158b699732cf80aafe
import importlib.util
import os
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


def _dependency_path(slug, repo_root):
    module_name = slug.replace("-", "_")
    base = Path(repo_root) / "gen" / slug
    if not base.is_dir():
        gen = next(p for p in Path(conv_modeler.__file__).resolve().parents if p.name == "gen")
        base = gen / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat, module_name
    return base / module_name / "__init__.py", module_name


def _load_dependency(slug, repo_root="."):
    path, module_name = _dependency_path(slug, repo_root)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _batch(batches, entity):
    matches = [b for b in batches if field(b, "entity") == entity]
    assert len(matches) == 1, "expected exactly one batch for " + repr(entity)
    return matches[0]


def _entity_type(model, name):
    matches = [e for e in field(model, "entity_types") if field(e, "name") == name]
    assert len(matches) == 1, "expected exactly one entity type " + repr(name)
    return matches[0]


def _rows(batch):
    return [list(r) for r in field(batch, "rows")]


def test_ac_cmod_006_participants_entities_and_typed_tables():
    fp = _load_dependency("fp-records", ".")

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
        return types.SimpleNamespace(
            participant_id=pid, display_name=name, email=None, handle=None
        )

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

    g1 = make_fact("risk", "R1", "Due Date", "May")
    g2 = make_fact("risk", "R1", "due_date", "June")
    g3 = make_fact("risk", "R2", "Severity", "high")
    g4 = make_fact("action_item", "A1", "Owner", "Bo")
    g5 = make_fact("risk", "r1", "Due Date", "July")
    facts = [(g1, "m1"), (g2, "m1"), (g3, "m1"), (g4, "m1"), (g5, "m1")]

    model, batches = conv_modeler.model_conversations([c1], facts)
    batches = list(batches)

    cp = _batch(batches, "conversation_participant")
    assert _rows(cp) == [["c1", "a@x"], ["c1", "b@x"], ["c1", "z@x"]]

    part = _batch(batches, "participant")
    assert _rows(part) == [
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
        ["1", "R1", "May", "June", None],
        ["2", "R2", None, None, "high"],
    ]

    ai_fields = ["entity_key", "name", "owner"]
    ai_type = _entity_type(model, "action_item")
    assert [field(f, "name") for f in field(ai_type, "fields")] == ai_fields
    ai = _batch(batches, "action_item")
    assert list(field(ai, "columns")) == ai_fields
    assert _rows(ai) == [["3", "A1", "Bo"]]