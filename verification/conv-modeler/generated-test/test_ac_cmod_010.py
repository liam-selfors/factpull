# hotdocs-criterion: sha256:82eb58ef919c9e7a7b15ec501b5143a773521f37da39eee2cf3f4dce9bf9f80b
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


def _module_path(base, module_name):
    flat = base / (module_name + ".py")
    if flat.is_file():
        return flat
    pkg = base / module_name / "__init__.py"
    if pkg.is_file():
        return pkg
    return None


def _tool_gen():
    here = Path(conv_modeler.__file__).resolve()
    for p in here.parents:
        if p.name == "gen":
            return p
    for p in here.parents:
        if (p / "gen").is_dir():
            return p / "gen"
    return None


def fp_records():
    candidates = [Path(os.getcwd()) / "gen" / "fp-records"]
    tool_gen = _tool_gen()
    if tool_gen is not None:
        candidates.append(tool_gen / "fp-records")
    path = None
    for base in candidates:
        if base.is_dir():
            path = _module_path(base, "fp_records")
            if path is not None:
                break
    assert path is not None, "fp-records module not found"
    existing = sys.modules.get("fp_records")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "fp_records")


def make_conversation():
    participant = types.SimpleNamespace(
        participant_id="a@x", display_name="A", email=None, handle=None
    )
    m1 = types.SimpleNamespace(
        message_id="m1", sender="a@x", sent_at="2026-01-05T09:00:00Z",
        start_seconds=None, end_seconds=None, reply_to=None,
        location="message 1", text="t",
    )
    m2 = types.SimpleNamespace(
        message_id="m2", sender="a@x", sent_at="2026-01-07T09:00:00Z",
        start_seconds=None, end_seconds=None, reply_to=None,
        location="message 2", text="t",
    )
    return types.SimpleNamespace(
        conversation_id="c1", source_id="s", medium="email", title="T",
        started_at=None, participants=[participant], messages=[m1, m2],
    )


def make_facts(fr):
    f1 = fr.Fact(
        kind="attribute", entity_type="project", entity_name="Alpha",
        attribute="cost", value="2000", value_type="string",
        evidence=fr.Evidence(
            source_id="s", location=fr.Location(start=0, end=16),
            quote="Alpha costs 2000", confidence=0.9,
        ),
    )
    a1 = fr.Fact(
        kind="attribute", entity_type="project", entity_name="Lighthouse",
        attribute="sponsor", value="Dana", value_type="string",
        evidence=fr.Evidence(
            source_id="s", location=fr.Location(),
            quote="Dana backs Lighthouse", confidence=1.0,
        ),
    )
    f2 = fr.Fact(
        kind="attribute", entity_type="project", entity_name="Lighthouse",
        attribute="sponsor", value="Dana", value_type="string",
        evidence=fr.Evidence(
            source_id="s", location=fr.Location(start=3, end=19),
            quote="Dana sponsors it", confidence=0.8,
        ),
    )
    return f1, a1, f2


A = {
    "correction_id": "x3",
    "actor": "person:ann",
    "at": "2026-12-27T10:00:00Z",
    "value": "Dana",
    "added": True,
}


def batch_for(batches, entity):
    found = [b for b in batches if field(b, "entity") == entity]
    assert len(found) == 1, [field(b, "entity") for b in batches]
    return found[0]


def provenance_of(batch):
    return list(field(batch, "provenance"))


def sponsor_row(prov):
    rows = [
        p for p in prov
        if field(p, "entity") == "project"
        and str(field(p, "entity_key")) == "2"
        and field(p, "field") == "sponsor"
    ]
    assert len(rows) == 1, rows
    return rows[0]


EXPECTED_ROWS = [["1", "Alpha", "2000", None], ["2", "Lighthouse", None, "Dana"]]


def test_ac_cmod_010_added_correction_provenance():
    fr = fp_records()
    c1 = make_conversation()
    f1, a1, f2 = make_facts(fr)

    # First call: no current
    model, batches = conv_modeler.model_conversations(
        [c1], [(f1, "m1"), (a1, "m2")]
    )
    project = batch_for(batches, "project")
    assert list(field(project, "columns")) == ["entity_key", "name", "cost", "sponsor"]
    assert [list(r) for r in field(project, "rows")] == EXPECTED_ROWS
    fact = batch_for(batches, "fact")
    assert len(list(field(fact, "rows"))) == 2

    # Second call: with current, a1 carries an added correction
    model, batches = conv_modeler.model_conversations(
        [c1], [(f1, "m1"), (a1, "m2")],
        current=[["K1", "2000", None, None], ["K2", "Dana", None, A]],
    )
    project = batch_for(batches, "project")
    assert list(field(project, "columns")) == ["entity_key", "name", "cost", "sponsor"]
    assert [list(r) for r in field(project, "rows")] == EXPECTED_ROWS
    row = sponsor_row(provenance_of(project))
    assert field(row, "source_id") == "s"
    assert field(row, "quote") == "Dana backs Lighthouse"
    assert float(field(row, "confidence")) == 1.0
    assert field(row, "location") == (
        "message 2; entered by person:ann at 2026-12-27T10:00:00Z (x3)"
    )

    # Third call: an extraction later finds the same value
    model, batches = conv_modeler.model_conversations(
        [c1], [(f1, "m1"), (a1, "m2"), (f2, "m1")],
        current=[
            ["K1", "2000", None, None],
            ["K2", "Dana", None, A],
            ["K2", "Dana", None, None],
        ],
    )
    project = batch_for(batches, "project")
    rows = [list(r) for r in field(project, "rows")]
    assert len(rows) == 2
    columns = list(field(project, "columns"))
    lighthouse = [r for r in rows if r[columns.index("name")] == "Lighthouse"]
    assert len(lighthouse) == 1
    assert lighthouse[0][columns.index("sponsor")] == "Dana"
    row = sponsor_row(provenance_of(project))
    assert field(row, "quote") == "Dana sponsors it"
    assert field(row, "location") == "message 1"