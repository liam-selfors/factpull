# hotdocs-criterion: sha256:e95dff334fb9deaace26d209db94465b52569292c14aa8bfdd11ab295d80baaf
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


def tool_root():
    gen = next(p for p in Path(conv_modeler.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def dep_path(slug):
    module_name = slug.replace("-", "_")
    base = tool_root() / "gen" / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat, module_name
    return base / module_name / "__init__.py", module_name


def get_dep(slug):
    path, module_name = dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def build_conversation():
    ada = types.SimpleNamespace(
        participant_id="ada@x", display_name="Ada Lovelace", email="ada@x", handle=None
    )
    m1 = types.SimpleNamespace(
        message_id="m1", sender="ada@x", sent_at="2025-03-01T09:00:00Z",
        start_seconds=None, end_seconds=None, reply_to=None,
        location="message 1", text="Fred owns the plan, due June 1.",
    )
    m2 = types.SimpleNamespace(
        message_id="m2", sender="bo@x", sent_at=None,
        start_seconds=1.5, end_seconds=3.0, reply_to="m1",
        location="message 2", text="OK",
    )
    return types.SimpleNamespace(
        conversation_id="c1", source_id="sources/q.mbox", medium="email", title="Plan",
        started_at="2025-03-01T09:00:00Z", participants=[ada], messages=[m1, m2],
    )


def build_facts(fpr):
    def ev(quote):
        return fpr.Evidence(
            source_id="sources/q.mbox",
            location=fpr.Location(start=0, end=len(quote)),
            quote=quote,
            confidence=0.9,
        )

    f1 = fpr.Fact(
        kind="entity", entity_type="action_item", entity_name="Prepare plan",
        evidence=ev("Fred owns the plan"),
    )
    f2 = fpr.Fact(
        kind="attribute", entity_type="action_item", entity_name="prepare plan",
        attribute="Due Date", value="June 1", value_type="date",
        evidence=ev("due June 1"),
    )
    f3 = fpr.Fact(
        kind="relationship", entity_type="action_item", entity_name="Prepare plan",
        relation="owned_by", target_type="person", target_name="Ada Lovelace",
        evidence=ev("Fred owns"),
    )
    f4 = fpr.Fact(
        kind="entity", entity_type="person", entity_name="Fred",
        evidence=ev("Fred"),
    )
    return [(f1, "m1"), (f2, "m1"), (f3, "m1"), (f4, "m1")]


def test_ac_cmod_004_falls_back_to_tool_root_dependencies(tmp_path):
    r = tmp_path / "r"
    r.mkdir()
    assert not (r / "gen").exists()

    fpr = get_dep("fp-records")
    facts = build_facts(fpr)
    c1 = build_conversation()

    result = conv_modeler.model_conversations([c1], facts, repo_root=str(r))
    model, batches = result

    fpr_now = get_dep("fp-records")
    rl = get_dep("record-loader")

    fp_path, _ = dep_path("fp-records")
    rl_path, _ = dep_path("record-loader")

    assert isinstance(model, fpr_now.LogicalModel), (
        "model type " + repr(type(model)) + " from "
        + repr(getattr(sys.modules.get(type(model).__module__), "__file__", None))
        + " is not LogicalModel of " + repr(str(fp_path))
    )

    batches = list(batches)
    assert len(batches) > 0
    for batch in batches:
        assert isinstance(batch, rl.RowBatch), (
            "batch type " + repr(type(batch)) + " from "
            + repr(getattr(sys.modules.get(type(batch).__module__), "__file__", None))
            + " is not RowBatch of " + repr(str(rl_path))
        )