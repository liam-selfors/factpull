# hotdocs-criterion: sha256:9fed9990bb6fff620172e23579ef3fd977f42514ec93738cab5e182680b81f90
import importlib.util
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


def _load_dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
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
        conversation_id="c1", source_id="sources/q.mbox", medium="email", title="Plan",
        started_at="2025-03-01T09:00:00Z", participants=[ada], messages=[m1, m2],
    )


def _facts(fp, message_id, f1_start=None, f1_end=None):
    def ev(quote, start=None, end=None):
        s = 0 if start is None else start
        e = len(quote) if end is None else end
        return fp.Evidence(
            source_id="sources/q.mbox",
            location=fp.Location(start=s, end=e),
            quote=quote,
            confidence=0.9,
        )

    f1 = fp.Fact(
        kind="entity", entity_type="action_item", entity_name="Prepare plan",
        evidence=ev("Fred owns the plan", f1_start, f1_end),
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
    return [(f, message_id) for f in (f1, f2, f3, f4)]


def _row_tuple(p):
    return (
        field(p, "entity"), field(p, "entity_key"), field(p, "field"),
        field(p, "source_id"), field(p, "location"), field(p, "quote"),
        float(field(p, "confidence")),
    )


def _action_item_provenance(result):
    _model, batches = result
    matches = [b for b in batches if field(b, "entity") == "action_item"]
    assert len(matches) == 1
    return [_row_tuple(p) for p in list(field(matches[0], "provenance"))]


def test_ac_cmod_003_provenance_with_message_location(tmp_path):
    fp = _load_dep("fp-records")
    _load_dep("record-loader")
    facts = _facts(fp, "m1")
    result = conv_modeler.model_conversations(
        [_conversation()], facts, repo_root=str(tmp_path)
    )
    rows = _action_item_provenance(result)
    assert rows == [
        ("action_item", "1", "name", "sources/q.mbox", "message 1", "Fred owns the plan", 0.9),
        ("action_item", "1", "due_date", "sources/q.mbox", "message 1", "due June 1", 0.9),
    ]


def test_ac_cmod_003_provenance_with_char_location_when_message_unknown(tmp_path):
    fp = _load_dep("fp-records")
    _load_dep("record-loader")
    facts = _facts(fp, None, f1_start=4, f1_end=22)
    result = conv_modeler.model_conversations(
        [_conversation()], facts, repo_root=str(tmp_path)
    )
    rows = _action_item_provenance(result)
    assert len(rows) >= 1
    assert rows[0][4] == "chars 4-22"