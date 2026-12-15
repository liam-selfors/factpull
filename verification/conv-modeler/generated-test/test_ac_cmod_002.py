# hotdocs-criterion: sha256:ee35cf062df76f1b44be378f1e7874b7125c08e7546e6d1402319977b1a101af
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


def _tool_root():
    return next(p for p in Path(conv_modeler.__file__).resolve().parents if p.name == "gen").parent


def _load_fp_records(root):
    base = root / "gen" / "fp-records"
    flat = base / "fp_records.py"
    path = flat if flat.is_file() else base / "fp_records" / "__init__.py"
    existing = sys.modules.get("fp_records")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fp_records")


def _fact(fp, kind, entity_type, entity_name, quote, attribute=None, value=None,
          value_type=None, relation=None, target_type=None, target_name=None):
    evidence = fp.Evidence(
        source_id="sources/q.mbox",
        location=fp.Location(start=0, end=len(quote)),
        quote=quote,
        confidence=0.9,
    )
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


def _rows(batch):
    return [list(r) for r in field(batch, "rows")]


def test_ac_cmod_002_rows_of_every_table():
    root = _tool_root()
    fp = _load_fp_records(root)

    ada = types.SimpleNamespace(participant_id="ada@x", display_name="Ada Lovelace",
                                email="ada@x", handle=None)
    m1 = types.SimpleNamespace(message_id="m1", sender="ada@x", sent_at="2025-03-01T09:00:00Z",
                               start_seconds=None, end_seconds=None, reply_to=None,
                               location="message 1", text="Fred owns the plan, due June 1.")
    m2 = types.SimpleNamespace(message_id="m2", sender="bo@x", sent_at=None,
                               start_seconds=1.5, end_seconds=3.0, reply_to="m1",
                               location="message 2", text="OK")
    c1 = types.SimpleNamespace(conversation_id="c1", source_id="sources/q.mbox", medium="email",
                               title="Plan", started_at="2025-03-01T09:00:00Z",
                               participants=[ada], messages=[m1, m2])

    f1 = _fact(fp, "entity", "action_item", "Prepare plan", "Fred owns the plan")
    f2 = _fact(fp, "attribute", "action_item", "prepare plan", "due June 1",
               attribute="Due Date", value="June 1", value_type="date")
    f3 = _fact(fp, "relationship", "action_item", "Prepare plan", "Fred owns",
               relation="owned_by", target_type="person", target_name="Ada Lovelace")
    f4 = _fact(fp, "entity", "person", "Fred", "Fred")
    facts = [(f1, "m1"), (f2, "m1"), (f3, "m1"), (f4, "m1")]

    model, batches = conv_modeler.model_conversations([c1], facts, repo_root=str(root))

    by_entity = {field(b, "entity"): b for b in batches}

    assert _rows(by_entity["participant"]) == [
        ["ada@x", "Ada Lovelace", "ada@x", None],
        ["bo@x", "bo@x", None, None],
    ]
    assert _rows(by_entity["message"]) == [
        ["m1", "c1", "ada@x", "2025-03-01T09:00:00Z", None, None, None, "message 1",
         "Fred owns the plan, due June 1."],
        ["m2", "c1", "bo@x", None, "1.5", "3.0", "m1", "message 2", "OK"],
    ]
    assert _rows(by_entity["entity"]) == [
        ["1", "action_item", "Prepare plan", None],
        ["2", "person", "Ada Lovelace", "ada@x"],
        ["3", "person", "Fred", None],
    ]
    assert _rows(by_entity["entity_link"]) == [["1", "owned_by", "2"]]
    assert _rows(by_entity["action_item"]) == [["1", "Prepare plan", "June 1"]]
    assert _rows(by_entity["person"]) == [["2", "Ada Lovelace"], ["3", "Fred"]]

    fact_batch = by_entity["fact"]
    fact_rows = _rows(fact_batch)
    assert len(fact_rows) == 4
    columns = list(field(fact_batch, "columns"))
    second = fact_rows[1]
    assert second[columns.index("value")] == "June 1"
    assert second[columns.index("confidence")] == "0.9"