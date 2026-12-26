# hotdocs-criterion: sha256:07a6eace9d07a072a2d2e3f92e412562abc945f3be3138c5942ea185c148e38b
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


def _gen_dir():
    return next(p for p in Path(conv_modeler.__file__).resolve().parents if p.name == "gen")


def _dep_path(slug):
    base = _gen_dir() / slug
    module_name = slug.replace("-", "_")
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    return base / module_name / "__init__.py"


def _tool_dep(slug):
    module_name = slug.replace("-", "_")
    path = _dep_path(slug).resolve()
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path:
            return existing
    return load_module(str(path), module_name)


def _conversation():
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
    return types.SimpleNamespace(
        conversation_id="c1",
        source_id="sources/q.mbox",
        medium="email",
        title="Plan",
        started_at="2025-03-01T09:00:00Z",
        participants=[ada],
        messages=[m1, m2],
    )


def _fact(fp, quote, **kw):
    evidence = fp.Evidence(
        source_id="sources/q.mbox",
        location=fp.Location(start=0, end=len(quote)),
        quote=quote,
        confidence=0.9,
    )
    return fp.Fact(evidence=evidence, **kw)


def test_ac_cmod_004_dependencies_fall_back_to_tool_root(tmp_path):
    r = tmp_path / "r"
    r.mkdir()
    assert not (r / "gen").exists()

    fp = _tool_dep("fp-records")
    rl = _tool_dep("record-loader")

    f1 = _fact(fp, "Fred owns the plan", kind="entity",
               entity_type="action_item", entity_name="Prepare plan")
    f2 = _fact(fp, "due June 1", kind="attribute",
               entity_type="action_item", entity_name="prepare plan",
               attribute="Due Date", value="June 1", value_type="date")
    f3 = _fact(fp, "Fred owns", kind="relationship",
               entity_type="action_item", entity_name="Prepare plan",
               relation="owned_by", target_type="person", target_name="Ada Lovelace")
    f4 = _fact(fp, "Fred", kind="entity", entity_type="person", entity_name="Fred")
    facts = [(f1, "m1"), (f2, "m1"), (f3, "m1"), (f4, "m1")]

    result = conv_modeler.model_conversations([_conversation()], facts, repo_root=str(r))
    model, batches = result

    assert isinstance(model, fp.LogicalModel)
    batches = list(batches)
    assert batches
    for batch in batches:
        assert isinstance(batch, rl.RowBatch)