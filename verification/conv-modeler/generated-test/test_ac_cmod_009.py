# hotdocs-criterion: sha256:411ff8423d3e9b34a0c0edf917ad4054d879e781179913275875b94024ffccc3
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


C = {"correction_id": "x1", "actor": "person:liam", "at": "2026-12-26T10:00:00Z", "value": "1000"}
CORR_LOC = "message 2; corrected x1 by person:liam at 2026-12-26T10:00:00Z"

_FP = []


def _gen_dirs():
    dirs = []
    try:
        for p in Path(conv_modeler.__file__).resolve().parents:
            if p.name == "gen":
                dirs.append(p)
                break
    except Exception:
        pass
    cwd_gen = Path.cwd() / "gen"
    if cwd_gen.is_dir():
        dirs.append(cwd_gen)
    return dirs


def _tool_root():
    for g in _gen_dirs():
        return str(g.parent)
    return None


def _fp():
    if _FP:
        return _FP[0]
    existing = sys.modules.get("fp_records")
    if existing is not None and hasattr(existing, "Fact") and hasattr(existing, "Evidence"):
        _FP.append(existing)
        return existing
    for g in _gen_dirs():
        base = g / "fp-records"
        path = base / "fp_records.py"
        if not path.is_file():
            path = base / "fp_records" / "__init__.py"
        if path.is_file():
            mod = load_module(str(path), "fp_records")
            _FP.append(mod)
            return mod
    raise AssertionError("fp-records module not found")


def make_conversation():
    participants = [
        types.SimpleNamespace(participant_id="a@x", display_name="A", email=None, handle=None),
        types.SimpleNamespace(participant_id="b@x", display_name="B", email=None, handle=None),
    ]
    messages = [
        types.SimpleNamespace(message_id="m1", sender="a@x", sent_at="2026-01-05T09:00:00Z",
                              start_seconds=None, end_seconds=None, reply_to=None,
                              location="message 1", text="t"),
        types.SimpleNamespace(message_id="m2", sender="b@x", sent_at="2026-01-07T09:00:00Z",
                              start_seconds=None, end_seconds=None, reply_to=None,
                              location="message 2", text="t"),
    ]
    return types.SimpleNamespace(conversation_id="c1", source_id="s", medium="email", title="T",
                                 started_at=None, participants=participants, messages=messages)


def make_fact(value, quote):
    fp = _fp()
    return fp.Fact(
        kind="attribute",
        entity_type="contract",
        entity_name="Alder",
        attribute="value",
        value=value,
        evidence=fp.Evidence(
            source_id="s",
            location=fp.Location(start=0, end=1),
            quote=quote,
            confidence=0.9,
        ),
    )


def make_facts(f2_value="10,000"):
    return [
        (make_fact("1,000", "worth 1,000"), "m1"),
        (make_fact(f2_value, "worth 10,000"), "m2"),
    ]


def run(current, facts=None):
    if facts is None:
        facts = make_facts()
    kwargs = {"current": current}
    root = _tool_root()
    if root is not None:
        kwargs["repo_root"] = root
    _model, batches = conv_modeler.model_conversations([make_conversation()], facts, **kwargs)
    contract = [b for b in batches if field(b, "entity") == "contract"]
    assert len(contract) == 1
    batch = contract[0]
    rows = [list(r) for r in field(batch, "rows")]
    prov = list(field(batch, "provenance"))
    value_prov = [
        p for p in prov
        if field(p, "field") == "value" and field(p, "entity_key") == "1"
        and field(p, "entity") == "contract"
    ]
    assert len(value_prov) == 1
    return list(field(batch, "columns")), rows, value_prov[0]


def test_corrected_fact_said_last_gives_value_and_names_correction():
    columns, rows, p = run([["K", "1000", None, None], ["K", "1000", None, C]])
    assert columns == ["entity_key", "name", "value"]
    assert rows == [["1", "Alder", "1000"]]
    assert field(p, "source_id") == "s"
    assert field(p, "quote") == "worth 10,000"
    assert field(p, "location") == CORR_LOC


def test_withdrawn_correction_shows_source_value():
    _columns, rows, p = run([["K", "10000", None], ["K", "10000", None]])
    assert rows == [["1", "Alder", "10,000"]]
    assert field(p, "quote") == "worth 10,000"
    assert field(p, "location") == "message 2"


def test_uncorrected_claim_value_written_another_way():
    _columns, rows, p = run([["K", "1000", None], ["K", "1000", None]])
    assert rows == [["1", "Alder", "1,000"]]
    assert field(p, "quote") == "worth 1,000"
    assert field(p, "location") == "message 1"


def test_correction_to_new_value_is_shown_with_correction():
    _columns, rows, p = run(
        [["K", "1200", None, None], ["K", "1200", None, dict(C, value="1200")]]
    )
    assert rows == [["1", "Alder", "1200"]]
    assert field(p, "location") == CORR_LOC


def test_uncorrected_fact_said_last_does_not_show_other_correction():
    _columns, _rows, p = run(
        [["K", "1000", None, dict(C, correction_id="x0")], ["K", "1000", None, None]],
        facts=make_facts(f2_value="1000"),
    )
    assert field(p, "quote") == "worth 10,000"
    assert field(p, "location") == "message 2"