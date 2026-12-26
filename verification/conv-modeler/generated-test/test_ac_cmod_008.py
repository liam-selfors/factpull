# hotdocs-criterion: sha256:60f1ecd08829f5db6b6ec3c1dcfae58e5550b3f1d72265c31f897b491798a757
"""AC-CMOD-008: typed table cells follow the value said last, or the claim's
current value / a person's resolution when `current` is given (R-CMOD-005)."""

import importlib.util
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


def _gen_dir():
    try:
        here = Path(conv_modeler.__file__).resolve()
    except (TypeError, AttributeError):
        here = None
    if here is not None:
        for p in here.parents:
            if p.name == "gen":
                return p
    cand = Path.cwd() / "gen"
    if cand.is_dir():
        return cand
    return None


def _repo_root():
    gen = _gen_dir()
    return str(gen.parent) if gen is not None else "."


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    roots = []
    cwd_gen = Path.cwd() / "gen"
    if (cwd_gen / slug).is_dir():
        roots.append(cwd_gen)
    gen = _gen_dir()
    if gen is not None:
        roots.append(gen)
    for root in roots:
        base = root / slug
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


def _fp_records():
    path = _dep_path("fp-records")
    existing = sys.modules.get("fp_records")
    if existing is not None and getattr(existing, "__file__", None):
        if path is None:
            return existing
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    assert path is not None, "fp-records module not found"
    return load_module(str(path), "fp_records")


def _conversation():
    participant = types.SimpleNamespace(
        participant_id="a@x", display_name="A", email=None, handle=None
    )

    def msg(message_id, sent_at):
        return types.SimpleNamespace(
            message_id=message_id,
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


def _fact(fp, name, value, quote):
    evidence = fp.Evidence(
        source_id="s",
        location=fp.Location(start=0, end=1),
        quote=quote,
        confidence=0.9,
    )
    return fp.Fact(
        kind="attribute",
        entity_type="project",
        entity_name=name,
        attribute="cost",
        value=value,
        value_type="string",
        evidence=evidence,
    )


def _facts():
    fp = _fp_records()
    return [
        (_fact(fp, "Project Alpha", "$2,000", "costs $2,000"), "m1"),
        (_fact(fp, "Project Alpha", "1000", "costs 1000"), "m2"),
        (_fact(fp, "Proj. Alpha", "1000", "about 1000"), "m2"),
    ]


def _run(current=None):
    kwargs = {"repo_root": _repo_root()}
    if current is not None:
        kwargs["current"] = current
    result = conv_modeler.model_conversations([_conversation()], _facts(), **kwargs)
    _model, batches = result
    project = [b for b in batches if field(b, "entity") == "project"]
    assert len(project) == 1, [field(b, "entity") for b in batches]
    batch = project[0]
    columns = list(field(batch, "columns"))
    assert columns == ["entity_key", "name", "cost"], columns
    rows = [list(r) for r in field(batch, "rows")]
    provenance = list(field(batch, "provenance"))
    return rows, provenance


def _cost_prov(provenance, key):
    found = [
        p
        for p in provenance
        if field(p, "entity") == "project"
        and field(p, "entity_key") == key
        and field(p, "field") == "cost"
    ]
    assert len(found) == 1, found
    return found[0]


def test_without_current_value_said_last():
    rows, _prov = _run()
    assert rows == [["1", "Project Alpha", "$2,000"], ["2", "Proj. Alpha", "1000"]]


def test_current_claim_joins_both_spellings():
    entry = ["K", "$2,000", None]
    rows, prov = _run(current=[list(entry), list(entry), list(entry)])
    assert rows == [["1", "Project Alpha", "$2,000"], ["2", "Proj. Alpha", "$2,000"]]
    for key in ("1", "2"):
        p = _cost_prov(prov, key)
        assert field(p, "source_id") == "s"
        assert field(p, "quote") == "costs $2,000"


def test_current_with_person_resolution():
    def entry():
        return [
            "K",
            "1500",
            {"actor": "person:liam", "at": "2026-12-24T10:00:00Z", "note": "checked the invoice"},
        ]

    rows, prov = _run(current=[entry(), entry(), entry()])
    assert len(rows) == 2
    assert rows[0][2] == "1500"
    assert rows[1][2] == "1500"
    for key in ("1", "2"):
        p = _cost_prov(prov, key)
        assert field(p, "source_id") == "factpull resolve"
        assert field(p, "location") == "2026-12-24T10:00:00Z"
        assert field(p, "quote") == "person:liam: checked the invoice"
        assert float(field(p, "confidence")) == 1.0


def test_current_without_value_or_claim():
    rows, prov = _run(current=[["K", None, None], None, None])
    assert len(rows) == 2
    assert rows[0][0] == "1"
    assert rows[0][2] is None
    p1 = _cost_prov(prov, "1")
    assert field(p1, "source_id") == ""
    assert field(p1, "location") == ""
    assert float(field(p1, "confidence")) == 0.0
    assert field(p1, "quote") == "no current value for claim K"
    assert rows[1][0] == "2"
    assert rows[1][2] is None
    p2 = _cost_prov(prov, "2")
    assert field(p2, "quote") == "no claim"