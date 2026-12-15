# hotdocs-criterion: sha256:c6521de0c00c6268dbfd624cf496be529ff76115daaa0bfa67c3d0253fca2d7b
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


def tool_gen_dir():
    return next(p for p in Path(conv_modeler.__file__).resolve().parents if p.name == "gen")


def dependency_path(slug, module_name):
    base = tool_gen_dir() / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    return base / module_name / "__init__.py"


def shared_module(slug, module_name):
    path = dependency_path(slug, module_name).resolve()
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path:
            return existing
    return load_module(str(path), module_name)


def make_fact(fp, kind, entity_type, entity_name, quote, attribute=None, value=None,
              value_type=None, relation=None, target_type=None, target_name=None):
    evidence = fp.Evidence(
        source_id="sources/q.mbox",
        location=fp.Location(start=0, end=len(quote)),
        quote=quote,
        confidence=0.9,
    )
    return fp.Fact(
        kind=kind,
        entity_type=entity_type,
        entity_name=entity_name,
        attribute=attribute,
        value=value,
        value_type=value_type,
        target_type=target_type,
        target_name=target_name,
        relation=relation,
        evidence=evidence,
    )


def test_ac_cmod_004_dependencies_fall_back_to_tool_root(tmp_path):
    fp = shared_module("fp-records", "fp_records")
    rl = shared_module("record-loader", "record_loader")

    r = tmp_path / "r"
    r.mkdir()
    assert not (r / "gen").exists()
    assert os.listdir(str(r)) == []

    ada = types.SimpleNamespace(
        participant_id="ada@x",
        display_name="Ada Lovelace",
        email="ada@x",
        handle=None,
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

    f1 = make_fact(fp, "entity", "action_item", "Prepare plan", "Fred owns the plan")
    f2 = make_fact(fp, "attribute", "action_item", "prepare plan", "due June 1",
                   attribute="Due Date", value="June 1", value_type="date")
    f3 = make_fact(fp, "relationship", "action_item", "Prepare plan", "Fred owns",
                   relation="owned_by", target_type="person", target_name="Ada Lovelace")
    f4 = make_fact(fp, "entity", "person", "Fred", "Fred")
    facts = [(f1, "m1"), (f2, "m1"), (f3, "m1"), (f4, "m1")]

    result = conv_modeler.model_conversations([c1], facts, repo_root=str(r))
    model, batches = result

    assert isinstance(model, fp.LogicalModel), (
        "model is " + repr(type(model)) + " from " + repr(getattr(type(model), "__module__", None))
    )
    batches = list(batches)
    assert len(batches) > 0
    for batch in batches:
        assert isinstance(batch, rl.RowBatch), (
            "batch is " + repr(type(batch)) + " from " + repr(getattr(type(batch), "__module__", None))
        )
        assert isinstance(field(batch, "entity"), str)