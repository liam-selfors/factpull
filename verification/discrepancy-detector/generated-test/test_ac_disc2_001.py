# hotdocs-criterion: sha256:5fd59ab5e8b7c8b29b65f69cf2e526669d3cfcd34272cd2df6ce99dc89c2b66b
import dataclasses
import importlib.util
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


def _find_gen():
    try:
        here = Path(discrepancy_detector.__file__).resolve()
    except Exception:
        return None
    for p in here.parents:
        if p.name == "gen":
            return p
    return None


def _fact_ledger_dir():
    cwd_dir = Path(os.getcwd()) / "gen" / "fact-ledger"
    if cwd_dir.is_dir():
        return cwd_dir, str(Path(os.getcwd()))
    gen = _find_gen()
    if gen is not None and (gen / "fact-ledger").is_dir():
        return gen / "fact-ledger", str(gen.parent)
    return None, None


def _fact_ledger():
    base, repo_root = _fact_ledger_dir()
    if base is None:
        return None, None
    path = base / "fact_ledger.py"
    if not path.is_file():
        path = base / "fact_ledger" / "__init__.py"
    if not path.is_file():
        return None, None
    path = path.resolve()
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path:
            return existing, repo_root
    return load_module(str(path), "fact_ledger"), repo_root


def _normalize(text):
    if text is None:
        return ""
    return " ".join(str(text).casefold().split())


def _local_claim_key(fact):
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


@dataclasses.dataclass(eq=True)
class _LocalLedger:
    runs: list
    observations: list
    events: list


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


def _rel():
    return {
        "kind": "relationship",
        "entity_type": "decision",
        "entity_name": "Remove LCD",
        "attribute": None,
        "value": None,
        "value_type": None,
        "target_type": "decision",
        "target_name": "Basic LCD",
        "relation": "supersedes",
        "evidence": _evidence(),
    }


def _run(run_id, content_hash, pass_no, started_at):
    return {
        "run_id": run_id,
        "kind": "extract",
        "source_id": "s",
        "content_hash": content_hash,
        "model": "m",
        "prompt_version": "p",
        "pass_no": pass_no,
        "output_digest": "d" + run_id,
        "started_at": started_at,
    }


def test_ac_disc2_001_claims_values_and_current_value():
    fl, repo_root = _fact_ledger()
    claim_key = fl.claim_key if fl is not None else _local_claim_key
    ledger_cls = fl.Ledger if fl is not None else _LocalLedger

    runs = [
        _run("r1", "h1", 1, "2026-12-09T10:00:00Z"),
        _run("r2", "h1", 2, "2026-12-09T10:00:01Z"),
        _run("r0", "h0", 1, "2026-12-01T10:00:00Z"),
    ]

    specs = [
        ("o0", "r0", _attr("Case thickness", "3 cm")),
        ("o1", "r1", _attr("Case thickness", "2.5 cm")),
        ("o2", "r2", _attr("case thickness", "2.5 cm")),
        ("o3", "r1", _entity("action_item", "Write report")),
        ("o4", "r1", _attr("Case thickness", "2 cm")),
        ("o5", "r1", _rel()),
        ("o6", "r2", _rel()),
        ("o7", "r1", _entity("risk", "Yellow", 0.6)),
        ("o8", "r2", _entity("risk", "Yellow", 0.6)),
    ]
    observations = [
        {
            "observation_id": oid,
            "run_id": rid,
            "claim_key": claim_key(fact),
            "fact": fact,
            "message_id": None,
        }
        for oid, rid, fact in specs
    ]
    keys = {oid: claim_key(fact) for oid, _rid, fact in specs}

    ledger = ledger_cls(runs=runs, observations=observations, events=[])

    kwargs = {"now": "2026-12-09T11:00:00Z"}
    if repo_root is not None:
        kwargs["repo_root"] = repo_root
    detection = discrepancy_detector.detect(ledger, {"s": "h1"}, **kwargs)

    claims = list(field(detection, "claims"))
    assert [field(c, "claim_key") for c in claims] == [keys["o1"], keys["o3"], keys["o5"], keys["o7"]]

    case = claims[0]
    assert field(case, "entity_name") == "Case thickness"
    assert field(case, "subject") == "value"
    assert field(case, "support") == 2
    assert field(case, "runs") == 2
    assert field(case, "first_seen") == "2026-12-01T10:00:00Z"
    assert field(case, "last_seen") == "2026-12-09T10:00:01Z"
    assert field(case, "current_value") == "2 cm"

    case_values = [
        (field(v, "value"), field(v, "observations"))
        for v in field(detection, "values")
        if field(v, "claim_key") == keys["o1"]
    ]
    assert case_values == [("3 cm", 1), ("2.5 cm", 2), ("2 cm", 1)]

    write = claims[1]
    assert field(write, "entity_name") == "Write report"
    assert field(write, "support") == 1
    assert field(write, "runs") == 2