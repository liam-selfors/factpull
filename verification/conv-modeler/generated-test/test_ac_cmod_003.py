# hotdocs-criterion: sha256:7471d566daa5ed6d0e4936b48e0f1459824429c847f16d00bb23ea89d5b0fb7f
import importlib.util
import os
import sys
import types
from pathlib import Path

import conv_modeler


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _dep_file(gen_dir, slug):
    module_name = slug.replace("-", "_")
    base = Path(gen_dir) / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    pkg = base / module_name / "__init__.py"
    if pkg.is_file():
        return pkg
    return None


def _locate():
    """Return (repo_root, path to fp_records module file)."""
    candidates = []
    cwd_gen = Path(os.getcwd()) / "gen"
    if cwd_gen.is_dir():
        candidates.append(cwd_gen)
    for p in Path(conv_modeler.__file__).resolve().parents:
        if p.name == "gen":
            candidates.append(p)
            break
    for gen_dir in candidates:
        found = _dep_file(gen_dir, "fp-records")
        if found is not None:
            return str(gen_dir.parent), found
    raise AssertionError("cannot locate fp-records module under " + repr([str(c) for c in candidates]))


def _fp_records(path):
    existing = sys.modules.get("fp_records")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == Path(path).resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "fp_records")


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
        conversation_id="c1", source_id="sources/q.mbox", medium="email", title="Plan",
        started_at="2025-03-01T09:00:00Z", participants=[ada], messages=[m1, m2],
    )


def _ev(fp, quote, start=None, end=None):
    if start is None:
        start, end = 0, len(quote)
    return fp.Evidence(
        source_id="sources/q.mbox",
        location=fp.Location(start=start, end=end),
        quote=quote,
        confidence=0.9,
    )


def _facts(fp, message_id, f1_start=None, f1_end=None):
    f1 = fp.Fact(
        kind="entity", entity_type="action_item", entity_name="Prepare plan",
        evidence=_ev(fp, "Fred owns the plan", f1_start, f1_end),
    )
    f2 = fp.Fact(
        kind="attribute", entity_type="action_item", entity_name="prepare plan",
        attribute="Due Date", value="June 1", value_type="date",
        evidence=_ev(fp, "due June 1"),
    )
    f3 = fp.Fact(
        kind="relationship", entity_type="action_item", entity_name="Prepare plan",
        relation="owned_by", target_type="person", target_name="Ada Lovelace",
        evidence=_ev(fp, "Fred owns"),
    )
    f4 = fp.Fact(
        kind="entity", entity_type="person", entity_name="Fred",
        evidence=_ev(fp, "Fred"),
    )
    return [(f, message_id) for f in (f1, f2, f3, f4)]


def _batch(batches, entity):
    found = [b for b in batches if field(b, "entity") == entity]
    assert len(found) == 1, [field(b, "entity") for b in batches]
    return found[0]


def _prov_tuple(p):
    return (
        field(p, "entity"),
        field(p, "entity_key"),
        field(p, "field"),
        field(p, "source_id"),
        field(p, "location"),
        field(p, "quote"),
        field(p, "confidence"),
    )


def test_provenance_uses_message_location_when_message_known():
    repo_root, fp_path = _locate()
    fp = _fp_records(fp_path)
    facts = _facts(fp, "m1")
    result = conv_modeler.model_conversations([_conversation()], facts, repo_root=repo_root)
    _model, batches = result
    batch = _batch(batches, "action_item")
    prov = [_prov_tuple(p) for p in field(batch, "provenance")]
    assert prov == [
        ("action_item", "1", "name", "sources/q.mbox", "message 1", "Fred owns the plan", 0.9),
        ("action_item", "1", "due_date", "sources/q.mbox", "message 1", "due June 1", 0.9),
    ]


def test_provenance_uses_char_range_when_message_unknown():
    repo_root, fp_path = _locate()
    fp = _fp_records(fp_path)
    facts = _facts(fp, None, f1_start=4, f1_end=22)
    _model, batches = conv_modeler.model_conversations(
        [_conversation()], facts, repo_root=repo_root
    )
    batch = _batch(batches, "action_item")
    prov = list(field(batch, "provenance"))
    assert prov
    assert field(prov[0], "location") == "chars 4-22"