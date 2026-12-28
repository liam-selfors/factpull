# hotdocs-criterion: sha256:681b75a6d490026baeb5316ca8c2c399edb7ea528cec1709433c6825fffd1457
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


def _same_file(a, b):
    try:
        return os.path.realpath(str(a)) == os.path.realpath(str(b))
    except Exception:
        return False


def load_shared(path, module_name):
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and _same_file(existing_file, path):
            return existing
    return load_module(str(path), module_name)


def tool_root():
    gen = next(p for p in Path(conv_modeler.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def dep_path(root, slug):
    module_name = slug.replace("-", "_")
    base = root / "gen" / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    return base / module_name / "__init__.py"


def make_fact(fp, kind, entity_type, entity_name, quote, attribute=None, value=None,
              value_type=None, relation=None, target_type=None, target_name=None):
    location = fp.Location(start=0, end=len(quote))
    evidence = fp.Evidence(source_id="sources/q.mbox", location=location, quote=quote, confidence=0.9)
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


def test_ac_cmod_004_falls_back_to_tool_root_dependencies(tmp_path):
    root = tool_root()
    fp_path = dep_path(root, "fp-records")
    rl_path = dep_path(root, "record-loader")
    assert fp_path.is_file()
    assert rl_path.is_file()

    fp = load_shared(fp_path, "fp_records")
    rl = load_shared(rl_path, "record_loader")

    r = tmp_path / "r"
    r.mkdir()
    assert not (r / "gen").exists()

    c1 = types.SimpleNamespace(
        conversation_id="c1",
        source_id="sources/q.mbox",
        medium="email",
        title="Plan",
        started_at="2025-03-01T09:00:00Z",
        participants=[
            types.SimpleNamespace(
                participant_id="ada@x",
                display_name="Ada Lovelace",
                email="ada@x",
                handle=None,
            )
        ],
        messages=[
            types.SimpleNamespace(
                message_id="m1",
                sender="ada@x",
                sent_at="2025-03-01T09:00:00Z",
                start_seconds=None,
                end_seconds=None,
                reply_to=None,
                location="message 1",
                text="Fred owns the plan, due June 1.",
            ),
            types.SimpleNamespace(
                message_id="m2",
                sender="bo@x",
                sent_at=None,
                start_seconds=1.5,
                end_seconds=3.0,
                reply_to="m1",
                location="message 2",
                text="OK",
            ),
        ],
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

    fp_now = sys.modules.get("fp_records")
    rl_now = sys.modules.get("record_loader")
    logical_model_cls = fp.LogicalModel
    row_batch_cls = rl.RowBatch
    # The loader may have reused our modules (same file) or re-stored them; either way
    # the classes must come from the tool root's files.
    if fp_now is not None and _same_file(getattr(fp_now, "__file__", ""), fp_path):
        logical_model_cls = fp_now.LogicalModel
    if rl_now is not None and _same_file(getattr(rl_now, "__file__", ""), rl_path):
        row_batch_cls = rl_now.RowBatch

    assert isinstance(model, logical_model_cls)
    assert isinstance(model, fp.LogicalModel)
    batches = list(batches)
    assert len(batches) > 0
    for batch in batches:
        assert isinstance(batch, row_batch_cls)
        assert isinstance(batch, rl.RowBatch)