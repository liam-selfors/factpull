# hotdocs-criterion: sha256:3c9a9738d39739dafc6daeea7c167f8e258612e020883c674d04c48d0d0b7f81
import importlib.util
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import conv_modeler


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tool_gen():
    try:
        here = Path(conv_modeler.__file__).resolve()
    except Exception:
        return None
    for p in here.parents:
        if p.name == "gen":
            return p
    return None


def _module_file(base, module_name):
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    pkg = base / module_name / "__init__.py"
    if pkg.is_file():
        return pkg
    return None


def _repo_root_and_fp_path():
    slug = "fp-records"
    module_name = "fp_records"
    cwd_base = Path(os.getcwd()) / "gen" / slug
    if cwd_base.is_dir():
        path = _module_file(cwd_base, module_name)
        if path is not None:
            return str(Path(os.getcwd())), path, module_name
    gen = _tool_gen()
    assert gen is not None, "no gen directory above conv_modeler.py"
    path = _module_file(gen / slug, module_name)
    assert path is not None, "fp-records module not found under " + str(gen)
    return str(gen.parent), path, module_name


def _fp_records():
    repo_root, path, name = _repo_root_and_fp_path()
    existing = sys.modules.get(name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return repo_root, existing
        except OSError:
            pass
    return repo_root, load_module(str(path), name)


def _conversation():
    ada = SimpleNamespace(participant_id="ada@x", display_name="Ada Lovelace", email="ada@x", handle=None)
    m1 = SimpleNamespace(
        message_id="m1", sender="ada@x", sent_at="2025-03-01T09:00:00Z",
        start_seconds=None, end_seconds=None, reply_to=None,
        location="message 1", text="Fred owns the plan, due June 1.",
    )
    m2 = SimpleNamespace(
        message_id="m2", sender="bo@x", sent_at=None,
        start_seconds=1.5, end_seconds=3.0, reply_to="m1",
        location="message 2", text="OK",
    )
    return SimpleNamespace(
        conversation_id="c1", source_id="sources/q.mbox", medium="email", title="Plan",
        started_at="2025-03-01T09:00:00Z", participants=[ada], messages=[m1, m2],
    )


def _facts(fp, message_id, f1_location=None):
    def ev(quote, loc=None):
        if loc is None:
            loc = fp.Location(start=0, end=len(quote))
        return fp.Evidence(source_id="sources/q.mbox", location=loc, quote=quote, confidence=0.9)

    f1 = fp.Fact(
        kind="entity", entity_type="action_item", entity_name="Prepare plan",
        evidence=ev("Fred owns the plan", f1_location),
    )
    f2 = fp.Fact(
        kind="attribute", entity_type="action_item", entity_name="prepare plan",
        attribute="Due Date", value="June 1", value_type="date",
        evidence=ev("due June 1"),
    )
    f3 = fp.Fact(
        kind="relationship", entity_type="action_item", entity_name="Prepare plan",
        relation="owned_by", target_type="person", target_name="Ada Lovelace",
        evidence=ev("Fred owns"),
    )
    f4 = fp.Fact(
        kind="entity", entity_type="person", entity_name="Fred",
        evidence=ev("Fred"),
    )
    return [(f1, message_id), (f2, message_id), (f3, message_id), (f4, message_id)]


def _row_tuple(row):
    return (
        field(row, "entity"), field(row, "entity_key"), field(row, "field"),
        field(row, "source_id"), field(row, "location"), field(row, "quote"),
        field(row, "confidence"),
    )


def _action_item_provenance(batches):
    matches = [b for b in batches if field(b, "entity") == "action_item"]
    assert len(matches) == 1, [field(b, "entity") for b in batches]
    return [_row_tuple(r) for r in field(matches[0], "provenance")]


def test_provenance_with_known_message():
    repo_root, fp = _fp_records()
    facts = _facts(fp, "m1")
    result = conv_modeler.model_conversations([_conversation()], facts, repo_root=repo_root)
    _model, batches = result
    rows = _action_item_provenance(list(batches))
    assert rows == [
        ("action_item", "1", "name", "sources/q.mbox", "message 1", "Fred owns the plan", 0.9),
        ("action_item", "1", "due_date", "sources/q.mbox", "message 1", "due June 1", 0.9),
    ]


def test_provenance_without_message_uses_char_range():
    repo_root, fp = _fp_records()
    facts = _facts(fp, None, f1_location=fp.Location(start=4, end=22))
    result = conv_modeler.model_conversations([_conversation()], facts, repo_root=repo_root)
    _model, batches = result
    rows = _action_item_provenance(list(batches))
    assert rows, "action_item batch has no provenance rows"
    assert rows[0][4] == "chars 4-22"