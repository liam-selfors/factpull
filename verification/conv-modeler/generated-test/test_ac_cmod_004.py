# hotdocs-criterion: sha256:a4efc20e1c2ac56b0107b924925d58dcf894ade32f4d6d51cddfc390a82f913a
import importlib.util
import inspect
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
        return flat.resolve()
    return (base / module_name / "__init__.py").resolve()


def get_dep(slug):
    module_name = slug.replace("-", "_")
    path = dep_path(slug)
    existing = sys.modules.get(module_name)
    if existing is not None:
        f = getattr(existing, "__file__", None)
        if f is not None and Path(f).resolve() == path:
            return existing
    return load_module(str(path), module_name)


def make_fact(fpr, kind, entity_type, entity_name, quote, attribute=None, value=None,
              value_type=None, relation=None, target_type=None, target_name=None):
    evidence = fpr.Evidence(
        source_id="sources/q.mbox",
        location=fpr.Location(start=0, end=len(quote)),
        quote=quote,
        confidence=0.9,
    )
    return fpr.Fact(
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


def test_ac_cmod_004_loads_dependencies_from_tool_root(tmp_path):
    fpr = get_dep("fp-records")
    rl = get_dep("record-loader")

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
    c1 = types.SimpleNamespace(
        conversation_id="c1", source_id="sources/q.mbox", medium="email", title="Plan",
        started_at="2025-03-01T09:00:00Z", participants=[ada], messages=[m1, m2],
    )

    f1 = make_fact(fpr, "entity", "action_item", "Prepare plan", "Fred owns the plan")
    f2 = make_fact(fpr, "attribute", "action_item", "prepare plan", "due June 1",
                   attribute="Due Date", value="June 1", value_type="date")
    f3 = make_fact(fpr, "relationship", "action_item", "Prepare plan", "Fred owns",
                   relation="owned_by", target_type="person", target_name="Ada Lovelace")
    f4 = make_fact(fpr, "entity", "person", "Fred", "Fred")
    facts = [(f1, "m1"), (f2, "m1"), (f3, "m1"), (f4, "m1")]

    r = tmp_path / "r"
    r.mkdir()
    assert not (r / "gen").exists()

    result = conv_modeler.model_conversations([c1], facts, repo_root=str(r))
    model, batches = result

    # The model's class comes from the tool root's fp-records.
    assert type(model).__name__ == "LogicalModel"
    assert Path(inspect.getfile(type(model))).resolve() == dep_path("fp-records")
    assert isinstance(model, fpr.LogicalModel)

    batches = list(batches)
    assert len(batches) > 0
    for batch in batches:
        assert type(batch).__name__ == "RowBatch"
        assert Path(inspect.getfile(type(batch))).resolve() == dep_path("record-loader")
        assert isinstance(batch, rl.RowBatch)

    # Nothing was created under the empty repo_root.
    assert not (r / "gen").exists()