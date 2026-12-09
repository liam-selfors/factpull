# hotdocs-criterion: sha256:5e95aa02a8a6c57db993e9290b4c0301b903e3f1e43231020d2e6271c2467641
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


def _tool_root():
    gen = next(p for p in Path(conv_modeler.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    base = _tool_root() / "gen" / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat, module_name
    return base / module_name / "__init__.py", module_name


def _tool_module(slug):
    path, module_name = _dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _make_fact(fpr, quote, **kwargs):
    evidence = fpr.Evidence(
        source_id="sources/q.mbox",
        location=fpr.Location(start=0, end=len(quote)),
        quote=quote,
        confidence=0.9,
    )
    return fpr.Fact(evidence=evidence, **kwargs)


def test_ac_cmod_004_falls_back_to_tool_root_dependencies(tmp_path):
    fpr = _tool_module("fp-records")
    rl = _tool_module("record-loader")

    r = tmp_path / "r"
    r.mkdir()
    assert not (r / "gen").exists()

    ada = types.SimpleNamespace(
        participant_id="ada@x", display_name="Ada Lovelace", email="ada@x", handle=None
    )
    m1 = types.SimpleNamespace(
        message_id="m1",
        sender="ada@x",
        sent_at="2025-03-01T09:00:00Z",
        start_seconds=None,
        end_seconds=None,
        reply_to=None,
        location="message 1",
        text="Fred owns the plan, due June 1.",
    )
    m2 = types.SimpleNamespace(
        message_id="m2",
        sender="bo@x",
        sent_at=None,
        start_seconds=1.5,
        end_seconds=3.0,
        reply_to="m1",
        location="message 2",
        text="OK",
    )
    c1 = types.SimpleNamespace(
        conversation_id="c1",
        source_id="sources/q.mbox",
        medium="email",
        title="Plan",
        started_at="2025-03-01T09:00:00Z",
        participants=[ada],
        messages=[m1, m2],
    )

    f1 = _make_fact(
        fpr, "Fred owns the plan",
        kind="entity", entity_type="action_item", entity_name="Prepare plan",
    )
    f2 = _make_fact(
        fpr, "due June 1",
        kind="attribute", entity_type="action_item", entity_name="prepare plan",
        attribute="Due Date", value="June 1", value_type="date",
    )
    f3 = _make_fact(
        fpr, "Fred owns",
        kind="relationship", entity_type="action_item", entity_name="Prepare plan",
        relation="owned_by", target_type="person", target_name="Ada Lovelace",
    )
    f4 = _make_fact(
        fpr, "Fred",
        kind="entity", entity_type="person", entity_name="Fred",
    )
    facts = [(f1, "m1"), (f2, "m1"), (f3, "m1"), (f4, "m1")]

    result = conv_modeler.model_conversations([c1], facts, repo_root=str(r))
    model, batches = result

    assert isinstance(model, fpr.LogicalModel), (
        "model is " + repr(type(model)) + " from " + repr(getattr(type(model), "__module__", None))
    )
    batches = list(batches)
    assert len(batches) > 0
    for batch in batches:
        assert isinstance(batch, rl.RowBatch), (
            "batch is " + repr(type(batch)) + " from " + repr(getattr(type(batch), "__module__", None))
        )