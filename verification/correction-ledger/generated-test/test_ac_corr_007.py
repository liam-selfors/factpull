# hotdocs-criterion: sha256:159f183e2a1cd36ee5d2addd935c4a41b575ac51534e4f3d9cd62192e05f2d9a
import copy
import dataclasses
import importlib.util
import sys
from pathlib import Path

import correction_ledger


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


@dataclasses.dataclass(eq=True)
class _LocalLedger:
    runs: list
    observations: list
    events: list


def _dep_path(slug):
    module_name = slug.replace("-", "_")
    candidates = []
    local = Path.cwd() / "gen" / slug
    if local.is_dir():
        candidates.append(local)
    try:
        here = Path(correction_ledger.__file__).resolve()
        gen = next((p for p in here.parents if p.name == "gen"), None)
    except Exception:
        gen = None
    if gen is not None:
        candidates.append(gen / slug)
    for base in candidates:
        flat = base / (module_name + ".py")
        if flat.is_file():
            return flat
        pkg = base / module_name / "__init__.py"
        if pkg.is_file():
            return pkg
    return None


def _ledger_class():
    try:
        path = _dep_path("fact-ledger")
        if path is None:
            return _LocalLedger
        path = path.resolve()
        existing = sys.modules.get("fact_ledger")
        if existing is not None and getattr(existing, "__file__", None):
            if Path(existing.__file__).resolve() == path:
                return getattr(existing, "Ledger", _LocalLedger)
        module = load_module(str(path), "fact_ledger")
        return getattr(module, "Ledger", _LocalLedger)
    except Exception:
        return _LocalLedger


SOURCE = "b.docx"
CURRENT = {"b.docx": "hb"}
FIRST_QUOTE = "The Alder contract is 10,000."


def _claim_key(entity_type):
    # fact-ledger claim_key for an attribute: attribute|<type>|<normalized name>|<normalized attribute>
    return "attribute|" + entity_type + "|alder|value"


def _run(pass_no):
    return {
        "run_id": "run" + str(pass_no),
        "kind": "extraction",
        "source_id": SOURCE,
        "content_hash": "hb",
        "model": "m",
        "prompt_version": "p",
        "pass_no": pass_no,
        "output_digest": "digest" + str(pass_no),
        "started_at": "2026-12-20T10:00:00Z",
    }


def _obs(oid, run, message_id, entity_type, quote, value="10,000"):
    fact = {
        "kind": "attribute",
        "entity_type": entity_type,
        "entity_name": "Alder",
        "attribute": "value",
        "value": value,
        "value_type": "amount",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {"source_id": SOURCE, "location": None, "quote": quote, "confidence": 0.9},
    }
    return {
        "observation_id": oid,
        "run_id": run["run_id"],
        "claim_key": _claim_key(entity_type),
        "fact": fact,
        "message_id": message_id,
    }


def _build(with_o4=False):
    r1 = _run(1)
    r2 = _run(2)
    obs = [
        _obs("o1", r1, "b.docx#4", "contract", FIRST_QUOTE),
        _obs("o2", r2, "b.docx#4", "project", "Alder contract is 10,000"),
        _obs("o3", r1, "b.docx#9", "contract", "Still 10,000 as far as I know."),
    ]
    if with_o4:
        obs.append(_obs("o4", r1, "b.docx#3", "contract", "Alder is 12,000.", value="12,000"))
    ledger_cls = _ledger_class()
    ledger = ledger_cls(runs=[r1, r2], observations=obs, events=[])
    return ledger, copy.deepcopy(obs)


def _record(message_id="b.docx#4", quote=FIRST_QUOTE):
    return {
        "correction_id": "x1",
        "at": "2026-12-26T10:00:00Z",
        "action": "corrected",
        "actor": "person:ann",
        "note": "per invoice",
        "verb": "source_wrong",
        "value": "1,000",
        "target": {
            "kind": "statement",
            "source_id": SOURCE,
            "message_id": message_id,
            "quote": quote,
            "stated_value": "10,000",
            "entity_name": "Alder",
            "attribute": "value",
            "entity_type": None,
        },
    }


def _by_id(applied):
    out = {}
    for o in field(applied, "observations"):
        out[field(o, "observation_id")] = o
    return out


def _extra(o, name):
    if isinstance(o, dict) and name in o:
        return o[name]
    if not isinstance(o, dict) and hasattr(o, name):
        return getattr(o, name)
    fact = field(o, "fact")
    return field(fact, name)


def _assert_corrected(o):
    assert field(field(o, "fact"), "value") == "1,000"
    assert _extra(o, "stated_value") == "10,000"
    assert _extra(o, "correction_id") == "x1"


def _assert_unchanged(o, original):
    if isinstance(o, dict):
        assert dict(o) == original
    else:
        assert o == original


def _status(applied):
    statuses = list(field(applied, "statuses"))
    assert len(statuses) == 1
    return field(statuses[0], "status"), field(statuses[0], "reason")


def test_exact_quote_applies_to_every_pass_reading():
    ledger, original = _build()
    applied = correction_ledger.apply(ledger, dict(CURRENT), [_record()])
    obs = _by_id(applied)
    _assert_corrected(obs["o1"])
    _assert_corrected(obs["o2"])
    _assert_unchanged(obs["o3"], original[2])
    assert _status(applied) == ("applied", None)


def test_quote_changed():
    ledger, original = _build()
    rec = _record(quote="The contract with Alder is 10,000.")
    applied = correction_ledger.apply(ledger, dict(CURRENT), [rec])
    obs = _by_id(applied)
    _assert_corrected(obs["o1"])
    _assert_corrected(obs["o2"])
    _assert_unchanged(obs["o3"], original[2])
    assert _status(applied) == ("applied", "quote_changed")


def test_message_changed():
    ledger, original = _build()
    rec = _record(message_id="b.docx#3")
    applied = correction_ledger.apply(ledger, dict(CURRENT), [rec])
    obs = _by_id(applied)
    _assert_corrected(obs["o1"])
    _assert_unchanged(obs["o2"], original[1])
    _assert_unchanged(obs["o3"], original[2])
    assert _status(applied) == ("applied", "message_changed")


def test_source_now_states_other_value():
    ledger, original = _build(with_o4=True)
    rec = _record(message_id="b.docx#3")
    applied = correction_ledger.apply(ledger, dict(CURRENT), [rec])
    result = list(field(applied, "observations"))
    assert len(result) == len(original)
    obs = _by_id(applied)
    for orig in original:
        _assert_unchanged(obs[orig["observation_id"]], orig)
    assert _status(applied) == ("not_applied", "source_now_states 12000")