# hotdocs-criterion: sha256:73b321c893574ba26554e6a234822dd85ec5fd1c1e992ca73596c33ca1d44144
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


def _find_gen():
    for p in Path(conv_modeler.__file__).resolve().parents:
        if p.name == "gen":
            return p
    return None


def _dep_file(root, slug):
    module_name = slug.replace("-", "_")
    base = Path(root) / "gen" / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    pkg = base / module_name / "__init__.py"
    if pkg.is_file():
        return pkg
    return None


_STATE = {}


def get_fp_records():
    """Return (fp_records module, repo_root to pass or None)."""
    if "fp" in _STATE:
        return _STATE["fp"], _STATE["root"]
    candidates = []
    cwd = os.getcwd()
    candidates.append(cwd)
    gen = _find_gen()
    if gen is not None:
        candidates.append(str(gen.parent))
    for root in candidates:
        path = _dep_file(root, "fp-records")
        if path is None:
            continue
        existing = sys.modules.get("fp_records")
        if existing is not None and getattr(existing, "__file__", None):
            if Path(existing.__file__).resolve() == path.resolve():
                _STATE["fp"], _STATE["root"] = existing, root
                return existing, root
        module = load_module(str(path), "fp_records")
        _STATE["fp"], _STATE["root"] = module, root
        return module, root
    # Fall back: let conv_modeler load its own dependency, then reuse it.
    try:
        conv_modeler.model_conversations([], [])
    except Exception:
        pass
    module = sys.modules.get("fp_records")
    assert module is not None, "could not locate fp_records"
    _STATE["fp"], _STATE["root"] = module, None
    return module, None


def run_model(conversations, facts, root):
    if root is None:
        return conv_modeler.model_conversations(conversations, facts)
    return conv_modeler.model_conversations(conversations, facts, repo_root=root)


def make_conversation():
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


def make_fact(fp, kind, entity_type, entity_name, quote, *, attribute=None, value=None,
              value_type=None, relation=None, target_type=None, target_name=None,
              start=None, end=None):
    if start is None:
        start = 0
    if end is None:
        end = len(quote)
    loc = fp.Location(start=start, end=end)
    ev = fp.Evidence(source_id="sources/q.mbox", location=loc, quote=quote, confidence=0.9)
    return fp.Fact(
        kind=kind, entity_type=entity_type, entity_name=entity_name,
        attribute=attribute, value=value, value_type=value_type,
        target_type=target_type, target_name=target_name, relation=relation,
        evidence=ev,
    )


def make_facts(fp, message_id, f1_start=None, f1_end=None):
    f1 = make_fact(fp, "entity", "action_item", "Prepare plan", "Fred owns the plan",
                   start=f1_start, end=f1_end)
    f2 = make_fact(fp, "attribute", "action_item", "prepare plan", "due June 1",
                   attribute="Due Date", value="June 1", value_type="date")
    f3 = make_fact(fp, "relationship", "action_item", "Prepare plan", "Fred owns",
                   relation="owned_by", target_type="person", target_name="Ada Lovelace")
    f4 = make_fact(fp, "entity", "person", "Fred", "Fred")
    return [(f1, message_id), (f2, message_id), (f3, message_id), (f4, message_id)]


def prov_tuple(row):
    return (
        field(row, "entity"),
        field(row, "entity_key"),
        field(row, "field"),
        field(row, "source_id"),
        field(row, "location"),
        field(row, "quote"),
        float(field(row, "confidence")),
    )


def action_item_batch(batches):
    found = [b for b in batches if field(b, "entity") == "action_item"]
    assert len(found) == 1, [field(b, "entity") for b in batches]
    return found[0]


def test_provenance_with_known_message():
    fp, root = get_fp_records()
    facts = make_facts(fp, "m1")
    _model, batches = run_model([make_conversation()], facts, root)
    batch = action_item_batch(batches)
    provenance = [prov_tuple(r) for r in field(batch, "provenance")]
    assert provenance == [
        ("action_item", "1", "name", "sources/q.mbox", "message 1", "Fred owns the plan", 0.9),
        ("action_item", "1", "due_date", "sources/q.mbox", "message 1", "due June 1", 0.9),
    ]


def test_provenance_without_message_uses_char_range():
    fp, root = get_fp_records()
    facts = make_facts(fp, None, f1_start=4, f1_end=22)
    _model, batches = run_model([make_conversation()], facts, root)
    batch = action_item_batch(batches)
    rows = list(field(batch, "provenance"))
    assert rows, "expected provenance rows"
    assert field(rows[0], "location") == "chars 4-22"