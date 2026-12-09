# hotdocs-criterion: sha256:f63eb3531d95be70e40d280dafd2067af5f3e01a8f4abb15526858ad1a611163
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
    gen = next(p for p in Path(conv_modeler.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def _load_fp_records(root):
    base = root / "gen" / "fp-records"
    path = base / "fp_records.py"
    if not path.is_file():
        path = base / "fp_records" / "__init__.py"
    existing = sys.modules.get("fp_records")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fp_records")


def _make_fact(fp, quote, **kw):
    loc = fp.Location(start=0, end=len(quote))
    ev = fp.Evidence(source_id="sources/q.mbox", location=loc, quote=quote, confidence=0.9)
    return fp.Fact(evidence=ev, **kw)


def _batches_by_entity(batches):
    out = {}
    for b in batches:
        out[field(b, "entity")] = b
    return out


def _rows(batch):
    return [list(r) for r in field(batch, "rows")]


def test_ac_cmod_002_rows():
    root = _tool_root()
    fp = _load_fp_records(root)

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

    f1 = _make_fact(fp, "Fred owns the plan", kind="entity",
                    entity_type="action_item", entity_name="Prepare plan")
    f2 = _make_fact(fp, "due June 1", kind="attribute",
                    entity_type="action_item", entity_name="prepare plan",
                    attribute="Due Date", value="June 1", value_type="date")
    f3 = _make_fact(fp, "Fred owns", kind="relationship",
                    entity_type="action_item", entity_name="Prepare plan",
                    relation="owned_by", target_type="person", target_name="Ada Lovelace")
    f4 = _make_fact(fp, "Fred", kind="entity", entity_type="person", entity_name="Fred")
    facts = [(f1, "m1"), (f2, "m1"), (f3, "m1"), (f4, "m1")]

    result = conv_modeler.model_conversations([c1], facts, repo_root=str(root))
    _model, batches = result
    by = _batches_by_entity(batches)

    assert _rows(by["participant"]) == [
        ["ada@x", "Ada Lovelace", "ada@x", None],
        ["bo@x", "bo@x", None, None],
    ]

    assert _rows(by["message"]) == [
        ["m1", "c1", "ada@x", "2025-03-01T09:00:00Z", None, None, None,
         "message 1", "Fred owns the plan, due June 1."],
        ["m2", "c1", "bo@x", None, "1.5", "3.0", "m1", "message 2", "OK"],
    ]

    assert _rows(by["entity"]) == [
        ["1", "action_item", "Prepare plan", None],
        ["2", "person", "Ada Lovelace", "ada@x"],
        ["3", "person", "Fred", None],
    ]

    assert _rows(by["entity_link"]) == [["1", "owned_by", "2"]]

    assert _rows(by["action_item"]) == [["1", "Prepare plan", "June 1"]]
    assert _rows(by["person"]) == [["2", "Ada Lovelace"], ["3", "Fred"]]

    fact_batch = by["fact"]
    fact_rows = _rows(fact_batch)
    assert len(fact_rows) == 4
    columns = list(field(fact_batch, "columns"))
    second = fact_rows[1]
    assert second[columns.index("value")] == "June 1"
    assert second[columns.index("confidence")] == "0.9"