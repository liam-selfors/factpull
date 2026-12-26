# hotdocs-criterion: sha256:12c76ee2554d5d3e933d544c870e619f45ae66c8d8e9cfde6f335818b02ce851
import dataclasses
import importlib.util
import os
import re
import sys
from pathlib import Path

import claim_matcher


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


@dataclasses.dataclass(eq=True)
class _LocalLedger:
    runs: list
    observations: list
    events: list


def _ledger_class():
    try:
        parents = Path(claim_matcher.__file__).resolve().parents
        gen = None
        for p in parents:
            if p.name == "gen":
                gen = p
                break
        if gen is None:
            return _LocalLedger
        base = gen / "fact-ledger"
        path = base / "fact_ledger.py"
        if not path.is_file():
            path = base / "fact_ledger" / "__init__.py"
        if not path.is_file():
            return _LocalLedger
        existing = sys.modules.get("fact_ledger")
        if existing is not None and getattr(existing, "__file__", None):
            if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
                return existing.Ledger
        return load_module(str(path), "fact_ledger").Ledger
    except Exception:
        return _LocalLedger


def _normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def _claim_key(fact):
    kind = fact["kind"]
    if kind == "entity":
        return "|".join(["entity", fact["entity_type"], _normalize(fact["entity_name"])])
    if kind == "attribute":
        return "|".join(["attribute", fact["entity_type"], _normalize(fact["entity_name"]),
                         _normalize(fact["attribute"])])
    return "|".join(["relationship", fact["entity_type"], _normalize(fact["entity_name"]),
                     _normalize(fact["relation"]), fact["target_type"],
                     _normalize(fact["target_name"])])


RUNS = {
    "ra": ("a", "ha", 1),
    "rb": ("b", "hb", 1),
    "rm1": ("m", "hm", 1),
    "rm2": ("m", "hm", 2),
}

CURRENT = {"a": "ha", "b": "hb", "m": "hm"}


def _runs():
    out = []
    for i, (rid, (src, h, pass_no)) in enumerate(RUNS.items()):
        out.append({
            "run_id": rid,
            "kind": "extract",
            "source_id": src,
            "content_hash": h,
            "model": "x",
            "prompt_version": "1",
            "pass_no": pass_no,
            "output_digest": "d" + rid,
            "started_at": "2024-01-01T00:00:0" + str(i) + "Z",
        })
    return out


def _attr(etype, name, attribute, value, quote, run):
    return ("attribute", etype, name, attribute, value, quote, run)


def _entity(etype, name, quote, run):
    return ("entity", etype, name, None, None, quote, run)


def _obs(label, spec):
    kind, etype, name, attribute, value, quote, run = spec
    src = RUNS[run][0]
    fact = {
        "kind": kind,
        "entity_type": etype,
        "entity_name": name,
        "attribute": attribute,
        "value": value,
        "value_type": "string" if kind == "attribute" else None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": {
            "source_id": src,
            "location": {"start": 0, "end": 5},
            "quote": quote,
            "confidence": 0.9,
        },
    }
    return {
        "observation_id": "o-" + label,
        "run_id": run,
        "claim_key": _claim_key(fact),
        "fact": fact,
        "message_id": None,
    }


FWD_QUOTE = "Kim will forward details of the room today."


def _specs(variant=False):
    f1_value = "today" if variant else "2001-12-26"
    f2_value = "Kim" if variant else "Kimberly Hillis"
    specs = [
        ("f1", _attr("action_item", "Forward room details", "due_date", f1_value, FWD_QUOTE, "rm1")),
        ("f2", _attr("action_item", "Forward room details", "owner", f2_value, FWD_QUOTE, "rm2")),
        ("p1", _entity("person", "Kimberly Hillis", "Kimberly Hillis", "rm1")),
        ("d1", _attr("project", "Alder", "deadline", "2024-04-01", "Alder is due 1 April", "ra")),
        ("d2", _attr("project", "Alder", "due_date", "2024-04-03", "due date moved to 3 April", "rb")),
        ("c1", _attr("project", "Alder", "budget", "1000", "budget of 1000", "ra")),
        ("c2", _attr("project", "Alder", "cost", "1200", "it will cost 1200", "rb")),
        ("v1", _attr("decision", "power source", "choice", "battery", "battery only", "rm1")),
        ("v2", _attr("decision", "power source", "value", "battery only", "battery only", "rm2")),
    ]
    if variant:
        specs.append(("f3", _attr("action_item", "Send minutes", "due_date", "friday",
                                  "minutes by friday", "rm1")))
        specs.append(("f4", _attr("action_item", "Send minutes", "owner", "Mei",
                                  "Mei sends the minutes", "rm1")))
    return specs


def _ledger(variant=False):
    specs = _specs(variant)
    labels = [label for label, _ in specs]
    observations = [_obs(label, spec) for label, spec in specs]
    by_label = {label: spec for label, spec in specs}
    Ledger = _ledger_class()
    ledger = Ledger(runs=_runs(), observations=observations, events=[])
    return ledger, labels, by_label


LINE_RE = re.compile(r'^(\d+)\. (\S+) "(.*?)": (.*?) = ')


def _make_stub(by_label, groups):
    def stub(system, prompt, schema, *, model, cache_dir=None):
        numbers = {}
        for line in prompt.split("\n"):
            m = LINE_RE.match(line)
            if m:
                numbers[(m.group(3), m.group(4))] = int(m.group(1))
        out = []
        for group in groups:
            members = []
            for label in group:
                spec = by_label[label]
                key = (spec[2], spec[3])
                if key in numbers:
                    members.append(numbers[key])
            if len(members) == len(group):
                out.append({"members": members, "confidence": 0.9})
        return {"groups": out}
    return stub


PAIRS = [("f1", "f2"), ("d1", "d2"), ("c1", "c2"), ("v1", "v2")]


def _keys(result, labels):
    obs = field(result, "observations")
    assert len(obs) == len(labels)
    return {label: field(o, "claim_key") for label, o in zip(labels, obs)}


def test_kind_veto_keeps_date_and_person_apart(tmp_path):
    ledger, labels, by_label = _ledger()
    V = []
    result = claim_matcher.canonicalize(ledger, dict(CURRENT), model="m1",
                                        call=_make_stub(by_label, PAIRS),
                                        vetoes=V, repo_root=str(tmp_path))
    keys = _keys(result, labels)
    assert keys["f2"] == "attribute|action_item|forward room details|owner"
    assert V == [{
        "rule": "kind",
        "claim_key": "attribute|action_item|forward room details|due_date",
        "other_claim_key": "attribute|action_item|forward room details|owner",
        "confidence": 0.9,
    }]
    assert keys["d2"] == keys["d1"] == "attribute|project|alder|deadline"
    assert keys["c2"] == keys["c1"] == "attribute|project|alder|budget"
    assert keys["v2"] == keys["v1"] == "attribute|decision|power source|choice"


def test_cooccur_veto_when_one_reading_gave_both_slots(tmp_path):
    ledger, labels, by_label = _ledger(variant=True)
    V = []
    result = claim_matcher.canonicalize(ledger, dict(CURRENT), model="m1",
                                        call=_make_stub(by_label, PAIRS),
                                        vetoes=V, repo_root=str(tmp_path))
    keys = _keys(result, labels)
    assert keys["f2"] == "attribute|action_item|forward room details|owner"
    assert len(V) >= 1
    assert field(V[0], "rule") == "cooccur"


def test_vetoed_member_does_not_stop_others_from_joining(tmp_path):
    ledger, labels, by_label = _ledger()
    V = []
    result = claim_matcher.canonicalize(ledger, dict(CURRENT), model="m1",
                                        call=_make_stub(by_label, [("f1", "f2", "d1")]),
                                        vetoes=V, repo_root=str(tmp_path))
    keys = _keys(result, labels)
    assert keys["f2"] == "attribute|action_item|forward room details|owner"
    assert keys["d1"] == keys["f1"] == "attribute|action_item|forward room details|due_date"
    assert len(V) == 1