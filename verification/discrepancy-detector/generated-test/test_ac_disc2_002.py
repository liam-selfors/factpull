# hotdocs-criterion: sha256:b4e72aafc91c2a29566e7879e48c73de24dfe4553492c6b29b76ae8a05c63d52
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


def _candidate_ledger_paths():
    paths = []
    try:
        for p in Path(discrepancy_detector.__file__).resolve().parents:
            if p.name == "gen":
                paths.append(p / "fact-ledger")
                break
    except Exception:
        pass
    paths.append(Path.cwd() / "gen" / "fact-ledger")
    return paths


def _ledger_class():
    existing = sys.modules.get("fact_ledger")
    if existing is not None and hasattr(existing, "Ledger"):
        return existing.Ledger
    for base in _candidate_ledger_paths():
        for path in (base / "fact_ledger.py", base / "fact_ledger" / "__init__.py"):
            if path.is_file():
                try:
                    mod = load_module(str(path), "fact_ledger")
                    return mod.Ledger
                except Exception:
                    sys.modules.pop("fact_ledger", None)
    return _LocalLedger


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def _claim_key(fact):
    kind = fact["kind"]
    if kind == "entity":
        parts = ["entity", fact["entity_type"], _normalize(fact["entity_name"])]
    elif kind == "attribute":
        parts = [
            "attribute",
            fact["entity_type"],
            _normalize(fact["entity_name"]),
            _normalize(fact["attribute"]),
        ]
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


def _run_id(source_id, content_hash, model, prompt_version, pass_no, digest):
    return _sha16(
        "|".join([source_id, content_hash, model, prompt_version, str(pass_no), digest])
    )


def _observation_id(run_id, fact):
    return _sha16(
        run_id
        + "|"
        + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    )


def _evidence(confidence):
    return {
        "source_id": "s",
        "location": {"start": 0, "end": 1},
        "quote": "q",
        "confidence": confidence,
    }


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


def _entity(etype, name, confidence=0.9):
    return {
        "kind": "entity",
        "entity_type": etype,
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


def _run(content_hash, pass_no, started_at, digest):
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
    r1 = _run("h1", 1, "2026-12-09T10:00:00Z", "d1")
    r2 = _run("h1", 2, "2026-12-09T10:00:01Z", "d2")
    r0 = _run("h0", 1, "2026-12-01T10:00:00Z", "d0")
    o = {}
    o[0] = _obs(r0, _attr("Case thickness", "3 cm"))
    o[1] = _obs(r1, _attr("Case thickness", "2.5 cm"))
    o[2] = _obs(r2, _attr("case thickness", "2.5 cm"))
    o[3] = _obs(r1, _entity("action_item", "Write report"))
    o[4] = _obs(r1, _attr("Case thickness", "2 cm"))
    o[5] = _obs(r1, _rel("Remove LCD", "supersedes", "decision", "Basic LCD"))
    o[6] = _obs(r2, _rel("Remove LCD", "supersedes", "decision", "Basic LCD"))
    o[7] = _obs(r1, _entity("risk", "Yellow", 0.6))
    o[8] = _obs(r2, _entity("risk", "Yellow", 0.6))
    order = [0, 1, 2, 3, 4, 5, 6, 7] + ([8] if include_o8 else [])
    observations = [o[i] for i in order]
    ledger_cls = _ledger_class()
    ledger = ledger_cls(runs=[r1, r2, r0], observations=observations, events=[])
    return ledger, o


def test_ac_disc2_002_kinds_values_and_checks(tmp_path):
    ledger, o = _build(include_o8=True)
    detection = discrepancy_detector.detect(
        ledger, {"s": "h1"}, now="2026-12-09T11:00:00Z", repo_root=str(tmp_path)
    )
    discs = list(field(detection, "discrepancies"))

    ck_case = o[1]["claim_key"]
    ck_report = o[3]["claim_key"]
    ck_lcd = o[5]["claim_key"]
    ck_yellow = o[7]["claim_key"]

    got = [
        (field(d, "kind"), field(d, "status"), field(d, "claim_key")) for d in discs
    ]
    assert got == [
        ("value_conflict", "open", ck_case),
        ("unstable", "open", ck_report),
        ("superseded", "accepted", ck_lcd),
    ]

    vc = discs[0]
    assert list(field(vc, "values")) == ["2 cm", "2.5 cm"]
    assert list(field(vc, "observation_ids")) == [
        o[1]["observation_id"],
        o[2]["observation_id"],
        o[4]["observation_id"],
    ]
    assert list(field(vc, "source_ids")) == ["s"]
    assert field(vc, "discrepancy_id") == discrepancy_detector.discrepancy_id(
        "value_conflict", ck_case
    )
    assert field(vc, "discrepancy_id") == _sha16("value_conflict|" + ck_case)
    assert field(vc, "suggested_check") == (
        "Values differ: 2 cm / 2.5 cm. Check the quoted evidence and resolve to one value."
    )

    un = discs[1]
    assert field(un, "suggested_check") == (
        'Seen in 1 of 2 passes. Re-read "q" in s and confirm or reject: '
        'action_item "Write report".'
    )

    assert all(field(d, "claim_key") != ck_yellow for d in discs)


def test_ac_disc2_002_unstable_suppresses_low_support(tmp_path):
    ledger, o = _build(include_o8=False)
    detection = discrepancy_detector.detect(
        ledger, {"s": "h1"}, now="2026-12-09T11:00:00Z", repo_root=str(tmp_path)
    )
    discs = list(field(detection, "discrepancies"))
    ck_yellow = o[7]["claim_key"]
    yellow_kinds = [field(d, "kind") for d in discs if field(d, "claim_key") == ck_yellow]
    assert "low_support" not in yellow_kinds
    assert "unstable" in yellow_kinds