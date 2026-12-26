# hotdocs-criterion: sha256:4951dddad8b9058ed109a5b5da2c64a9004fabb8fc6958a442fdc437e976f235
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
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat, module_name
    return base / module_name / "__init__.py", module_name


def _fp_records():
    path, module_name = _dep_path("fp-records")
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), module_name)


def _rows(batch):
    return [list(r) for r in field(batch, "rows")]


def _batch(batches, entity):
    found = [b for b in batches if field(b, "entity") == entity]
    assert len(found) == 1, "expected one batch for " + entity
    return found[0]


def test_ac_cmod_002_rows_of_every_table():
    fp = _fp_records()
    repo_root = str(_gen_dir().parent)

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

    def evidence(quote):
        return fp.Evidence(
            source_id="sources/q.mbox",
            location=fp.Location(start=0, end=len(quote)),
            quote=quote,
            confidence=0.9,
        )

    f1 = fp.Fact(
        kind="entity",
        entity_type="action_item",
        entity_name="Prepare plan",
        evidence=evidence("Fred owns the plan"),
    )
    f2 = fp.Fact(
        kind="attribute",
        entity_type="action_item",
        entity_name="prepare plan",
        attribute="Due Date",
        value="June 1",
        value_type="date",
        evidence=evidence("due June 1"),
    )
    f3 = fp.Fact(
        kind="relationship",
        entity_type="action_item",
        entity_name="Prepare plan",
        relation="owned_by",
        target_type="person",
        target_name="Ada Lovelace",
        evidence=evidence("Fred owns"),
    )
    f4 = fp.Fact(
        kind="entity",
        entity_type="person",
        entity_name="Fred",
        evidence=evidence("Fred"),
    )
    facts = [(f1, "m1"), (f2, "m1"), (f3, "m1"), (f4, "m1")]

    result = conv_modeler.model_conversations([c1], facts, repo_root=repo_root)
    _model, batches = result
    batches = list(batches)

    assert _rows(_batch(batches, "participant")) == [
        ["ada@x", "Ada Lovelace", "ada@x", None],
        ["bo@x", "bo@x", None, None],
    ]

    assert _rows(_batch(batches, "message")) == [
        ["m1", "c1", "ada@x", "2025-03-01T09:00:00Z", None, None, None,
         "message 1", "Fred owns the plan, due June 1."],
        ["m2", "c1", "bo@x", None, "1.5", "3.0", "m1", "message 2", "OK"],
    ]

    assert _rows(_batch(batches, "entity")) == [
        ["1", "action_item", "Prepare plan", None],
        ["2", "person", "Ada Lovelace", "ada@x"],
        ["3", "person", "Fred", None],
    ]

    assert _rows(_batch(batches, "entity_link")) == [["1", "owned_by", "2"]]

    assert _rows(_batch(batches, "action_item")) == [["1", "Prepare plan", "June 1"]]
    assert _rows(_batch(batches, "person")) == [["2", "Ada Lovelace"], ["3", "Fred"]]

    fact_batch = _batch(batches, "fact")
    fact_rows = _rows(fact_batch)
    assert len(fact_rows) == 4
    columns = list(field(fact_batch, "columns"))
    second = fact_rows[1]
    assert second[columns.index("value")] == "June 1"
    assert second[columns.index("confidence")] == "0.9"