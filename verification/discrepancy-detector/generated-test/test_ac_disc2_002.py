# hotdocs-criterion: sha256:22fbacd3fed36f5935819ef6fe75b8f3df1deab428b8088d033e15fd74d73f74
import dataclasses
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

import discrepancy_detector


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
        here = Path(discrepancy_detector.__file__).resolve()
        gens = [p for p in here.parents if p.name == "gen"]
        if not gens:
            return _LocalLedger
        base = gens[0] / "fact-ledger"
        flat = base / "fact_ledger.py"
        path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
        if not path.is_file():
            return _LocalLedger
        existing = sys.modules.get("fact_ledger")
        if existing is not None and getattr(existing, "__file__", None):
            if Path(existing.__file__).resolve() == path.resolve():
                return getattr(existing, "Ledger", _LocalLedger)
        mod = load_module(str(path), "fact_ledger")
        return getattr(mod, "Ledger", _LocalLedger)
    except Exception:
        return _LocalLedger


def _normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def _claim_key(fact):
    kind = fact["kind"]
    if kind == "entity":
        parts = ["entity", fact["entity_type"], _normalize(fact["entity_name"])]
    elif kind == "attribute":
        parts = ["attribute", fact["entity_type"], _normalize(fact["entity_name"]), _normalize(fact["attribute"])]
    else:
        parts = [
            "relationship",
            fact["entity_type"],
            _normalize(fact["entity_name"]),
            _normalize(fact["relation"]),
            fact["target_type"],
            _normalize(fact["target_name"]),
        ]
    return "|".join(parts)


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    return _sha16("|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest]))


def _observation_id(run_id, fact):
    return _sha16(run_id + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


def _evidence(confidence=0.9):
    return {"source_id": "s", "location": None, "quote": "q", "confidence": confidence}


def _attr(name, value):
    return {
        "kind": "attribute",
        "entity_type": "decision",
        "entity_name": name,
        "attribute": "value",
        "value": value,
        "value_type": "string",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": _evidence(),
    }


def _entity(entity_type, name, confidence=0.9):
    return {
        "kind": "entity",
        "entity_type": entity_type,
        "entity_name": name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": _evidence(confidence),
    }


def _rel(name, relation, target_type, target_name):
    return {
        "kind": "relationship",
        "entity_type": "decision",
        "entity_name": name,
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": target_type,
        "target_name": target_name,
        "relation": relation,
        "evidence": _evidence(),
    }


def _run(content_hash, pass_no, started_at):
    digest = "digest-" + content_hash + "-" + str(pass_no)
    rid = _run_id("s", content_hash, "m", "p", pass_no, digest)
    return {
        "run_id": rid,
        "kind": "extract",
        "source_id": "s",
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": pass_no,
        "output_digest": digest,
        "started_at": started_at,
    }


def _obs(run, fact):
    return {
        "observation_id": _observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": _claim_key(fact),
        "fact": fact,
        "message_id": None,
    }


def _build(include_o8=True):
    r1 = _run("h1", 1, "2026-12-09T10:00:00Z")
    r2 = _run("h1", 2, "2026-12-09T10:00:01Z")
    r0 = _run("h0", 1, "2026-12-01T10:00:00Z")
    o = {}
    o["o0"] = _obs(r0, _attr("Case thickness", "3 cm"))
    o["o1"] = _obs(r1, _attr("Case thickness", "2.5 cm"))
    o["o2"] = _obs(r2, _attr("case thickness", "2.5 cm"))
    o["o3"] = _obs(r1, _entity("action_item", "Write report"))
    o["o4"] = _obs(r1, _attr("Case thickness", "2 cm"))
    o["o5"] = _obs(r1, _rel("Remove LCD", "supersedes", "decision", "Basic LCD"))
    o["o6"] = _obs(r2, _rel("Remove LCD", "supersedes", "decision", "Basic LCD"))
    o["o7"] = _obs(r1, _entity("risk", "Yellow", 0.6))
    o["o8"] = _obs(r2, _entity("risk", "Yellow", 0.6))
    order = ["o0", "o1", "o2", "o3", "o4", "o5", "o6", "o7"]
    if include_o8:
        order.append("o8")
    Ledger = _ledger_class()
    ledger = Ledger(runs=[r1, r2, r0], observations=[o[k] for k in order], events=[])
    return ledger, o


def _claims_by_key(detection):
    return {field(c, "claim_key"): c for c in field(detection, "claims")}


def test_ac_disc2_002_kinds_values_and_checks(tmp_path):
    ledger, o = _build(include_o8=True)
    det = discrepancy_detector.detect(ledger, {"s": "h1"}, now="2026-12-09T11:00:00Z", repo_root=str(tmp_path))
    discs = list(field(det, "discrepancies"))

    ct_key = _claim_key(_attr("Case thickness", "x"))
    wr_key = _claim_key(_entity("action_item", "Write report"))
    rl_key = _claim_key(_rel("Remove LCD", "supersedes", "decision", "Basic LCD"))
    yellow_key = _claim_key(_entity("risk", "Yellow"))

    got = [(field(d, "kind"), field(d, "status"), field(d, "claim_key")) for d in discs]
    assert got == [
        ("value_conflict", "open", ct_key),
        ("unstable", "open", wr_key),
        ("superseded", "accepted", rl_key),
    ]

    vc = discs[0]
    assert list(field(vc, "values")) == ["2 cm", "2.5 cm"]
    assert list(field(vc, "observation_ids")) == [
        o["o1"]["observation_id"],
        o["o2"]["observation_id"],
        o["o4"]["observation_id"],
    ]
    assert list(field(vc, "source_ids")) == ["s"]
    expected_id = hashlib.sha256(("value_conflict|" + ct_key).encode("utf-8")).hexdigest()[:16]
    assert field(vc, "discrepancy_id") == discrepancy_detector.discrepancy_id("value_conflict", ct_key)
    assert field(vc, "discrepancy_id") == expected_id
    assert field(vc, "suggested_check") == (
        "Values differ: 2 cm / 2.5 cm. Check the quoted evidence and resolve to one value."
    )

    un = discs[1]
    assert field(un, "suggested_check") == (
        'Seen in 1 of 2 passes. Re-read "q" in s and confirm or reject: action_item "Write report".'
    )

    assert all(field(d, "claim_key") != yellow_key for d in discs)
    assert yellow_key in _claims_by_key(det)


def test_ac_disc2_002_without_o8_yellow_unstable_not_low_support(tmp_path):
    ledger, o = _build(include_o8=False)
    det = discrepancy_detector.detect(ledger, {"s": "h1"}, now="2026-12-09T11:00:00Z", repo_root=str(tmp_path))
    discs = list(field(det, "discrepancies"))
    yellow_key = _claim_key(_entity("risk", "Yellow"))

    yellow = [d for d in discs if field(d, "claim_key") == yellow_key]
    kinds = [field(d, "kind") for d in yellow]
    assert "low_support" not in kinds
    assert kinds == ["unstable"]
    assert field(yellow[0], "suggested_check") == (
        'Seen in 1 of 2 passes. Re-read "q" in s and confirm or reject: risk "Yellow".'
    )