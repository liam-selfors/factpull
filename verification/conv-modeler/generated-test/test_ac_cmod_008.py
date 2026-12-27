# hotdocs-criterion: sha256:10d8713f9435549df7b8a70719f1d29f1396ef40e87fd1c6cea043e56970c8a1
import importlib.util
import os
import sys
import types
from pathlib import Path

import pytest

import conv_modeler


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _module_path(base):
    flat = base / "fp_records.py"
    if flat.is_file():
        return flat
    pkg = base / "fp_records" / "__init__.py"
    if pkg.is_file():
        return pkg
    return None


def _candidates():
    out = []
    out.append(Path(os.getcwd()) / "gen" / "fp-records")
    here = Path(conv_modeler.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            out.append(p / "fp-records")
            break
    out.append(here.parent.parent / "fp-records")
    return out


_FP = []


def _fp():
    if _FP:
        return _FP[0]
    for base in _candidates():
        if not base.is_dir():
            continue
        path = _module_path(base)
        if path is None:
            continue
        existing = sys.modules.get("fp_records")
        if existing is not None and getattr(existing, "__file__", None):
            try:
                if Path(existing.__file__).resolve() == path.resolve():
                    _FP.append(existing)
                    return existing
            except OSError:
                pass
        mod = load_module(str(path), "fp_records")
        _FP.append(mod)
        return mod
    raise RuntimeError("fp-records not found")


def _conversation():
    participant = types.SimpleNamespace(
        participant_id="a@x", display_name="A", email=None, handle=None
    )

    def msg(mid, sent_at):
        return types.SimpleNamespace(
            message_id=mid,
            sender="a@x",
            sent_at=sent_at,
            start_seconds=None,
            end_seconds=None,
            reply_to=None,
            location=None,
            text="t",
        )

    return types.SimpleNamespace(
        conversation_id="c1",
        source_id="s",
        medium="email",
        title="T",
        started_at=None,
        participants=[participant],
        messages=[msg("m1", "2024-03-04T10:00:00Z"), msg("m2", "2024-01-15T09:00:00Z")],
    )


def _fact(name, value, quote):
    fp = _fp()
    return fp.Fact(
        kind="attribute",
        entity_type="project",
        entity_name=name,
        attribute="cost",
        value=value,
        value_type="string",
        evidence=fp.Evidence(
            source_id="s",
            location=fp.Location(start=0, end=1),
            quote=quote,
            confidence=0.9,
        ),
    )


def _facts():
    return [
        (_fact("Project Alpha", "$2,000", "costs $2,000"), "m1"),
        (_fact("Project Alpha", "1000", "costs 1000"), "m2"),
        (_fact("Proj. Alpha", "1000", "about 1000"), "m2"),
    ]


def _project(result):
    _model, batches = result
    for b in batches:
        if field(b, "entity") == "project":
            return b
    raise AssertionError("no project batch")


def _rows(batch):
    cols = list(field(batch, "columns"))
    i_key = cols.index("entity_key")
    i_name = cols.index("name")
    i_cost = cols.index("cost")
    return [[r[i_key], r[i_name], r[i_cost]] for r in field(batch, "rows")]


def _cost_prov(provs, key):
    matches = [
        p for p in provs if field(p, "entity_key") == key and field(p, "field") == "cost"
    ]
    assert len(matches) == 1, matches
    return matches[0]


def test_said_last_without_current():
    batch = _project(conv_modeler.model_conversations([_conversation()], _facts()))
    assert _rows(batch) == [["1", "Project Alpha", "$2,000"], ["2", "Proj. Alpha", "1000"]]


def test_claim_joins_both_spellings():
    current = [["K", "$2,000", None], ["K", "$2,000", None], ["K", "$2,000", None]]
    batch = _project(
        conv_modeler.model_conversations([_conversation()], _facts(), current=current)
    )
    assert _rows(batch) == [["1", "Project Alpha", "$2,000"], ["2", "Proj. Alpha", "$2,000"]]
    provs = list(field(batch, "provenance"))
    for key in ("1", "2"):
        p = _cost_prov(provs, key)
        assert field(p, "source_id") == "s"
        assert field(p, "quote") == "costs $2,000"


def test_resolution():
    res = {"actor": "person:liam", "at": "2026-12-24T10:00:00Z", "note": "checked the invoice"}
    current = [["K", "1500", dict(res)] for _ in range(3)]
    batch = _project(
        conv_modeler.model_conversations([_conversation()], _facts(), current=current)
    )
    rows = _rows(batch)
    assert rows[0][2] == "1500"
    assert rows[1][2] == "1500"
    provs = list(field(batch, "provenance"))
    for key in ("1", "2"):
        p = _cost_prov(provs, key)
        assert field(p, "source_id") == "factpull resolve"
        assert field(p, "location") == "2026-12-24T10:00:00Z"
        assert field(p, "quote") == "person:liam: checked the invoice"
        assert float(field(p, "confidence")) == 1.0


def test_no_current_value_and_no_claim():
    current = [["K", None, None], None, None]
    batch = _project(
        conv_modeler.model_conversations([_conversation()], _facts(), current=current)
    )
    rows = _rows(batch)
    assert rows[0][0] == "1"
    assert rows[0][2] is None
    assert rows[1][0] == "2"
    assert rows[1][2] is None
    provs = list(field(batch, "provenance"))
    p1 = _cost_prov(provs, "1")
    assert field(p1, "source_id") == ""
    assert field(p1, "location") == ""
    assert float(field(p1, "confidence")) == 0.0
    assert field(p1, "quote") == "no current value for claim K"
    p2 = _cost_prov(provs, "2")
    assert field(p2, "quote") == "no claim"