# hotdocs-criterion: sha256:5519b479209eb900d6e278ac07bbf63e2b90670fd7ecc9c3905d7b0cf24271c5
import dataclasses
import hashlib
import importlib.util
import json
import os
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


def _candidate_fact_ledger_paths():
    paths = []
    roots = []
    cwd_gen = Path(os.getcwd()) / "gen"
    if cwd_gen.is_dir():
        roots.append(cwd_gen)
    try:
        for p in Path(discrepancy_detector.__file__).resolve().parents:
            if p.name == "gen":
                roots.append(p)
                break
    except Exception:
        pass
    for gen in roots:
        base = gen / "fact-ledger"
        flat = base / "fact_ledger.py"
        pkg = base / "fact_ledger" / "__init__.py"
        if flat.is_file():
            paths.append(flat)
        elif pkg.is_file():
            paths.append(pkg)
    return paths


def _ledger_class():
    try:
        for path in _candidate_fact_ledger_paths():
            existing = sys.modules.get("fact_ledger")
            if existing is not None and getattr(existing, "__file__", None):
                if Path(existing.__file__).resolve() == path.resolve():
                    return existing.Ledger
            module = load_module(str(path), "fact_ledger")
            return module.Ledger
    except Exception:
        pass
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
        parts = ["attribute", fact["entity_type"], _normalize(fact["entity_name"]),
                 _normalize(fact["attribute"])]
    else:
        parts = ["relationship", fact["entity_type"], _normalize(fact["entity_name"]),
                 _normalize(fact["relation"]), fact["target_type"], _normalize(fact["target_name"])]
    return "|".join(parts)


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    return _sha16("|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest]))


def _observation_id(rid, fact):
    return _sha16(rid + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


def _evidence(confidence):
    return {"source_id": "s", "location": None, "quote": "q", "confidence": confidence}


def _attr(name, value, confidence=0.9):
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
        "evidence": _evidence(confidence),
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


def _rel(name, relation, target_type, target_name, confidence=0.9):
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
        "evidence": _evidence(confidence),
    }


def _run(content_hash, pass_no, started_at):
    digest = "d" + content_hash + str(pass_no)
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
    r0 = _run("h0", 1, "2026-12-01T10:00:00Z")
    r1 = _run("h1", 1, "2026-12-09T10:00:00Z")
    r2 = _run("h1", 2, "2026-12-09T10:00:01Z")
    obs = {
        "o0": _obs(r0, _attr("Case thickness", "3 cm")),
        "o1": _obs(r1, _attr("Case thickness", "2.5 cm")),
        "o2": _obs(r2, _attr("case thickness", "2.5 cm")),
        "o3": _obs(r1, _entity("action_item", "Write report")),
        "o4": _obs(r1, _attr("Case thickness", "2 cm")),
        "o5": _obs(r1, _rel("Remove LCD", "supersedes", "decision", "Basic LCD")),
        "o6": _obs(r2, _rel("Remove LCD", "supersedes", "decision", "Basic LCD")),
        "o7": _obs(r1, _entity("risk", "Yellow", 0.6)),
        "o8": _obs(r2, _entity("risk", "Yellow", 0.6)),
    }
    order = ["o0", "o1", "o2", "o3", "o4", "o5", "o6", "o7"]
    if include_o8:
        order.append("o8")
    ledger_cls = _ledger_class()
    ledger = ledger_cls(runs=[r0, r1, r2], observations=[obs[k] for k in order], events=[])
    return ledger, obs


def _detect(ledger):
    return discrepancy_detector.detect(ledger, {"s": "h1"}, now="2026-12-09T11:00:00Z")


def test_ac_disc2_002_value_conflict_unstable_superseded():
    ledger, obs = _build()
    detection = _detect(ledger)
    discs = list(field(detection, "discrepancies"))

    ck_case = obs["o1"]["claim_key"]
    ck_write = obs["o3"]["claim_key"]
    ck_lcd = obs["o5"]["claim_key"]
    ck_yellow = obs["o7"]["claim_key"]

    got = [(field(d, "kind"), field(d, "status"), field(d, "claim_key")) for d in discs]
    assert got == [
        ("value_conflict", "open", ck_case),
        ("unstable", "open", ck_write),
        ("superseded", "accepted", ck_lcd),
    ]

    vc = discs[0]
    assert list(field(vc, "values")) == ["2 cm", "2.5 cm"]
    assert list(field(vc, "observation_ids")) == [
        obs["o1"]["observation_id"],
        obs["o2"]["observation_id"],
        obs["o4"]["observation_id"],
    ]
    assert list(field(vc, "source_ids")) == ["s"]
    assert field(vc, "discrepancy_id") == discrepancy_detector.discrepancy_id("value_conflict", ck_case)
    assert field(vc, "discrepancy_id") == _sha16("value_conflict|" + ck_case)
    assert field(vc, "suggested_check") == (
        "Values differ: 2 cm / 2.5 cm. Check the quoted evidence and resolve to one value."
    )

    un = discs[1]
    assert field(un, "suggested_check") == (
        'Seen in 1 of 2 passes. Re-read "q" in s and confirm or reject: action_item "Write report".'
    )

    assert all(field(d, "claim_key") != ck_yellow for d in discs)


def test_ac_disc2_002_without_o8_yellow_not_low_support():
    ledger, obs = _build(include_o8=False)
    detection = _detect(ledger)
    discs = list(field(detection, "discrepancies"))
    ck_yellow = obs["o7"]["claim_key"]

    yellow = [d for d in discs if field(d, "claim_key") == ck_yellow]
    assert not any(field(d, "kind") == "low_support" for d in yellow)
    assert any(field(d, "kind") == "unstable" for d in yellow)