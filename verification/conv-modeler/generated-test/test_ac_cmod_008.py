# hotdocs-criterion: sha256:60df4f6d63ade63db4147c9f7745944f38da672de409e4ef91bb490c9338c92e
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


def _fp_records():
    gen = next(p for p in Path(conv_modeler.__file__).resolve().parents if p.name == "gen")
    base = gen / "fp-records"
    path = base / "fp_records.py" if (base / "fp_records.py").is_file() else base / "fp_records" / "__init__.py"
    existing = sys.modules.get("fp_records")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
                return existing
        except Exception:
            pass
    return load_module(str(path), "fp_records")


def _conversation():
    participant = types.SimpleNamespace(participant_id="a@x", display_name="A", email=None, handle=None)

    def message(mid, sent_at):
        return types.SimpleNamespace(
            message_id=mid, sender="a@x", sent_at=sent_at, start_seconds=None,
            end_seconds=None, reply_to=None, location=None, text="t",
        )

    return types.SimpleNamespace(
        conversation_id="c1", source_id="s", medium="email", title="T", started_at=None,
        participants=[participant],
        messages=[message("m1", "2024-03-04T10:00:00Z"), message("m2", "2024-01-15T09:00:00Z")],
    )


def _facts():
    fp = _fp_records()

    def fact(name, value, quote):
        return fp.Fact(
            kind="attribute", entity_type="project", entity_name=name,
            attribute="cost", value=value, value_type="string",
            evidence=fp.Evidence(
                source_id="s", location=fp.Location(start=0, end=1),
                quote=quote, confidence=0.9,
            ),
        )

    return [
        (fact("Project Alpha", "$2,000", "costs $2,000"), "m1"),
        (fact("Project Alpha", "1000", "costs 1000"), "m2"),
        (fact("Proj. Alpha", "1000", "about 1000"), "m2"),
    ]


def _project(result):
    model, batches = result
    batch = next(b for b in batches if field(b, "entity") == "project")
    columns = list(field(batch, "columns"))
    rows = [list(r) for r in field(batch, "rows")]
    prov = list(field(batch, "provenance"))
    return columns, rows, prov


def _cost_prov(prov, key):
    found = [
        p for p in prov
        if field(p, "entity") == "project" and field(p, "field") == "cost"
        and field(p, "entity_key") == key
    ]
    assert len(found) == 1, found
    return found[0]


def _cost(columns, rows, key):
    ki = columns.index("entity_key")
    ci = columns.index("cost")
    row = next(r for r in rows if r[ki] == key)
    return row[ci]


def test_without_current_said_last_value(tmp_path):
    result = conv_modeler.model_conversations([_conversation()], _facts(), repo_root=str(tmp_path))
    columns, rows, prov = _project(result)
    assert columns == ["entity_key", "name", "cost"]
    assert rows == [["1", "Project Alpha", "$2,000"], ["2", "Proj. Alpha", "1000"]]


def test_current_claim_joins_spellings(tmp_path):
    current = [["K", "$2,000", None], ["K", "$2,000", None], ["K", "$2,000", None]]
    result = conv_modeler.model_conversations(
        [_conversation()], _facts(), current=current, repo_root=str(tmp_path))
    columns, rows, prov = _project(result)
    assert columns == ["entity_key", "name", "cost"]
    assert rows == [["1", "Project Alpha", "$2,000"], ["2", "Proj. Alpha", "$2,000"]]
    for key in ("1", "2"):
        p = _cost_prov(prov, key)
        assert field(p, "source_id") == "s"
        assert field(p, "quote") == "costs $2,000"


def test_current_with_resolution(tmp_path):
    resolution = {"actor": "person:liam", "at": "2026-12-24T10:00:00Z", "note": "checked the invoice"}
    current = [["K", "1500", dict(resolution)] for _ in range(3)]
    result = conv_modeler.model_conversations(
        [_conversation()], _facts(), current=current, repo_root=str(tmp_path))
    columns, rows, prov = _project(result)
    for key in ("1", "2"):
        assert _cost(columns, rows, key) == "1500"
        p = _cost_prov(prov, key)
        assert field(p, "source_id") == "factpull resolve"
        assert field(p, "location") == "2026-12-24T10:00:00Z"
        assert field(p, "quote") == "person:liam: checked the invoice"
        assert field(p, "confidence") == 1.0


def test_current_without_value_or_claim(tmp_path):
    current = [["K", None, None], None, None]
    result = conv_modeler.model_conversations(
        [_conversation()], _facts(), current=current, repo_root=str(tmp_path))
    columns, rows, prov = _project(result)
    assert _cost(columns, rows, "1") is None
    p1 = _cost_prov(prov, "1")
    assert field(p1, "source_id") == ""
    assert field(p1, "location") == ""
    assert field(p1, "confidence") == 0.0
    assert field(p1, "quote") == "no current value for claim K"
    assert _cost(columns, rows, "2") is None
    p2 = _cost_prov(prov, "2")
    assert field(p2, "quote") == "no claim"