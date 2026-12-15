# hotdocs-criterion: sha256:7ed81e40547603946647fd47960f961427eba3e9176d3445a0b1922ea744926f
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
    for p in Path(conv_modeler.__file__).resolve().parents:
        if p.name == "gen":
            return p.parent
    return None


def _repo_root():
    cwd = Path.cwd().resolve()
    if (cwd / "gen" / "fp-records").is_dir():
        return cwd
    tool = _tool_root()
    if tool is not None:
        return tool
    return cwd


def _dep_path(root, slug):
    module_name = slug.replace("-", "_")
    candidates = []
    base = Path(root) / "gen" / slug
    if base.is_dir():
        candidates.append(base)
    tool = _tool_root()
    if tool is not None:
        candidates.append(tool / "gen" / slug)
    for b in candidates:
        flat = b / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = b / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    raise AssertionError("dependency " + slug + " not found")


def _dep(root, slug):
    module_name = slug.replace("-", "_")
    path = _dep_path(root, slug)
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _conversation():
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
        conversation_id="c1", source_id="sources/q.mbox", medium="email",
        title="Plan", started_at="2025-03-01T09:00:00Z",
        participants=[ada], messages=[m1, m2],
    )


def _evidence(quote, start=None, end=None):
    if start is None:
        start, end = 0, len(quote)
    return {
        "source_id": "sources/q.mbox",
        "location": {"row": None, "column": None, "pointer": None,
                     "start": start, "end": end, "page": None},
        "quote": quote,
        "confidence": 0.9,
    }


def _fact(fp, kind, entity_type, entity_name, evidence, attribute=None, value=None,
          value_type=None, target_type=None, target_name=None, relation=None):
    return fp.fact_from_dict({
        "kind": kind, "entity_type": entity_type, "entity_name": entity_name,
        "attribute": attribute, "value": value, "value_type": value_type,
        "target_type": target_type, "target_name": target_name, "relation": relation,
        "evidence": evidence,
    })


def _facts(fp, message_id, f1_start=None, f1_end=None):
    f1 = _fact(fp, "entity", "action_item", "Prepare plan",
               _evidence("Fred owns the plan", f1_start, f1_end))
    f2 = _fact(fp, "attribute", "action_item", "prepare plan", _evidence("due June 1"),
               attribute="Due Date", value="June 1", value_type="date")
    f3 = _fact(fp, "relationship", "action_item", "Prepare plan", _evidence("Fred owns"),
               relation="owned_by", target_type="person", target_name="Ada Lovelace")
    f4 = _fact(fp, "entity", "person", "Fred", _evidence("Fred"))
    return [(f1, message_id), (f2, message_id), (f3, message_id), (f4, message_id)]


def _batch(batches, entity):
    found = [b for b in batches if field(b, "entity") == entity]
    assert len(found) == 1, [field(b, "entity") for b in batches]
    return found[0]


def _row_tuple(row):
    return (
        field(row, "entity"),
        field(row, "entity_key"),
        field(row, "field"),
        field(row, "source_id"),
        field(row, "location"),
        field(row, "quote"),
        field(row, "confidence"),
    )


def test_provenance_uses_message_location():
    root = _repo_root()
    fp = _dep(root, "fp-records")
    result = conv_modeler.model_conversations(
        [_conversation()], _facts(fp, "m1"), repo_root=str(root)
    )
    _model, batches = result
    batch = _batch(batches, "action_item")
    rows = [_row_tuple(r) for r in field(batch, "provenance")]
    assert rows == [
        ("action_item", "1", "name", "sources/q.mbox", "message 1", "Fred owns the plan", 0.9),
        ("action_item", "1", "due_date", "sources/q.mbox", "message 1", "due June 1", 0.9),
    ]


def test_provenance_uses_char_range_without_message():
    root = _repo_root()
    fp = _dep(root, "fp-records")
    result = conv_modeler.model_conversations(
        [_conversation()], _facts(fp, None, 4, 22), repo_root=str(root)
    )
    _model, batches = result
    batch = _batch(batches, "action_item")
    provenance = list(field(batch, "provenance"))
    assert provenance
    assert field(provenance[0], "location") == "chars 4-22"