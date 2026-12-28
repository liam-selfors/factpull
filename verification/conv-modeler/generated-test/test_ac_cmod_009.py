# hotdocs-criterion: sha256:06e650ad71672261df9bfdbf09032cead911ebe8986619788d690e38bdcc7de0
import dataclasses
import importlib.util
import os
import sys
import types
from pathlib import Path
from typing import Optional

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
    try:
        here = Path(conv_modeler.__file__).resolve()
    except Exception:
        return None
    for p in here.parents:
        if p.name == "gen":
            return p
    return None


def _repo_root():
    gen = _gen_dir()
    if gen is not None:
        return str(gen.parent)
    return os.getcwd()


def _fp_path(root):
    base = Path(root) / "gen" / "fp-records"
    flat = base / "fp_records.py"
    if flat.is_file():
        return flat
    pkg = base / "fp_records" / "__init__.py"
    if pkg.is_file():
        return pkg
    return None


@dataclasses.dataclass
class _Location:
    row: Optional[int] = None
    column: Optional[str] = None
    pointer: Optional[str] = None
    start: Optional[int] = None
    end: Optional[int] = None
    page: Optional[int] = None


@dataclasses.dataclass
class _Evidence:
    source_id: str = ""
    location: object = None
    quote: str = ""
    confidence: float = 1.0


@dataclasses.dataclass
class _Fact:
    kind: str = ""
    entity_type: str = ""
    entity_name: str = ""
    attribute: Optional[str] = None
    value: object = None
    value_type: Optional[str] = None
    target_type: Optional[str] = None
    target_name: Optional[str] = None
    relation: Optional[str] = None
    evidence: object = None


_FP_CACHE = []


def _fp():
    if _FP_CACHE:
        return _FP_CACHE[0]
    module = None
    candidates = [_repo_root(), os.getcwd()]
    for root in candidates:
        path = _fp_path(root)
        if path is None:
            continue
        existing = sys.modules.get("fp_records")
        if existing is not None and getattr(existing, "__file__", None):
            try:
                if Path(existing.__file__).resolve() == path.resolve():
                    module = existing
                    break
            except OSError:
                pass
        try:
            module = load_module(str(path), "fp_records")
            break
        except Exception:
            module = None
    if module is None:
        module = types.SimpleNamespace(Location=_Location, Evidence=_Evidence, Fact=_Fact)
    _FP_CACHE.append(module)
    return module


def make_conversation():
    participants = [
        types.SimpleNamespace(participant_id="a@x", display_name="A", email=None, handle=None),
        types.SimpleNamespace(participant_id="b@x", display_name="B", email=None, handle=None),
    ]
    messages = [
        types.SimpleNamespace(
            message_id="m1", sender="a@x", sent_at="2026-01-05T09:00:00Z",
            start_seconds=None, end_seconds=None, reply_to=None,
            location="message 1", text="t",
        ),
        types.SimpleNamespace(
            message_id="m2", sender="b@x", sent_at="2026-01-07T09:00:00Z",
            start_seconds=None, end_seconds=None, reply_to=None,
            location="message 2", text="t",
        ),
    ]
    return types.SimpleNamespace(
        conversation_id="c1", source_id="s", medium="email", title="T",
        started_at=None, participants=participants, messages=messages,
    )


def make_fact(value, quote):
    fp = _fp()
    evidence = fp.Evidence(
        source_id="s",
        location=fp.Location(start=0, end=1),
        quote=quote,
        confidence=0.9,
    )
    return fp.Fact(
        kind="attribute", entity_type="contract", entity_name="Alder",
        attribute="value", value=value, value_type="string",
        evidence=evidence,
    )


def make_facts(f2_value="10,000"):
    return [
        (make_fact("1,000", "worth 1,000"), "m1"),
        (make_fact(f2_value, "worth 10,000"), "m2"),
    ]


C = {"correction_id": "x1", "actor": "person:liam", "at": "2026-12-26T10:00:00Z", "value": "1000"}
SUFFIX = "; corrected x1 by person:liam at 2026-12-26T10:00:00Z"


def run(current, f2_value="10,000"):
    result = conv_modeler.model_conversations(
        [make_conversation()], make_facts(f2_value), current=current, repo_root=_repo_root()
    )
    batches = result[1]
    batch = next(b for b in batches if field(b, "entity") == "contract")
    rows = [list(r) for r in field(batch, "rows")]
    assert len(rows) == 1
    columns = list(field(batch, "columns"))
    assert columns[:2] == ["entity_key", "name"]
    assert "value" in columns
    prov = [
        p for p in field(batch, "provenance")
        if field(p, "entity") == "contract"
        and field(p, "entity_key") == "1"
        and field(p, "field") == "value"
    ]
    assert len(prov) == 1
    return rows[0], prov[0]


def test_corrected_value_with_correction_provenance():
    row, prov = run([["K", "1000", None, None], ["K", "1000", None, dict(C)]])
    assert row == ["1", "Alder", "1000"]
    assert field(prov, "source_id") == "s"
    assert field(prov, "quote") == "worth 10,000"
    assert field(prov, "location") == "message 2" + SUFFIX


def test_withdrawn_correction_shows_source_value():
    row, prov = run([["K", "10000", None], ["K", "10000", None]])
    assert row == ["1", "Alder", "10,000"]
    assert field(prov, "quote") == "worth 10,000"
    assert field(prov, "location") == "message 2"


def test_value_written_another_way_keeps_wording():
    row, prov = run([["K", "1000", None], ["K", "1000", None]])
    assert row == ["1", "Alder", "1,000"]
    assert field(prov, "quote") == "worth 1,000"
    assert field(prov, "location") == "message 1"


def test_correction_to_new_value():
    row, prov = run([["K", "1200", None, None], ["K", "1200", None, dict(C, value="1200")]])
    assert row == ["1", "Alder", "1200"]
    assert field(prov, "location") == "message 2" + SUFFIX


def test_correction_on_earlier_fact_not_shown_when_later_fact_states_value():
    row, prov = run(
        [["K", "1000", None, dict(C, correction_id="x0")], ["K", "1000", None, None]],
        f2_value="1000",
    )
    assert field(prov, "quote") == "worth 10,000"
    assert field(prov, "location") == "message 2"