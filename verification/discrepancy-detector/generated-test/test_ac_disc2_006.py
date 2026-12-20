# hotdocs-criterion: sha256:0d83b3d27ce17e65bd373b936c89be12aa056e025ad64cf475891725b23181d5
import hashlib
import importlib.util
import json
import sys
import types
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


NOW = "2026-12-09T11:00:00Z"


def _tool_root():
    try:
        for p in Path(discrepancy_detector.__file__).resolve().parents:
            if p.name == "gen":
                return p.parent
    except Exception:
        pass
    return None


def _fact_ledger_module(tool_root):
    candidates = []
    for root in (Path.cwd(), tool_root):
        if root is None:
            continue
        base = Path(root) / "gen" / "fact-ledger"
        flat = base / "fact_ledger.py"
        pkg = base / "fact_ledger" / "__init__.py"
        if flat.is_file():
            candidates.append(flat)
        elif pkg.is_file():
            candidates.append(pkg)
    if not candidates:
        return None
    path = candidates[0]
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    try:
        return load_module(str(path), "fact_ledger")
    except Exception:
        return None


def _make_ledger(fl, runs, observations, events):
    if fl is not None and hasattr(fl, "Ledger"):
        try:
            return fl.Ledger(runs=runs, observations=observations, events=events)
        except Exception:
            pass
    return types.SimpleNamespace(runs=runs, observations=observations, events=events)


def _norm(t):
    if t is None:
        return ""
    return " ".join(str(t).casefold().split())


def _claim_key(fact):
    k = fact["kind"]
    if k == "entity":
        parts = ["entity", fact["entity_type"], _norm(fact["entity_name"])]
    elif k == "attribute":
        parts = ["attribute", fact["entity_type"], _norm(fact["entity_name"]), _norm(fact["attribute"])]
    else:
        parts = ["relationship", fact["entity_type"], _norm(fact["entity_name"]),
                 _norm(fact["relation"]), fact["target_type"], _norm(fact["target_name"])]
    return "|".join(parts)


def _sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _run_id(source_id, content_hash, model, prompt_version, pass_no, digest):
    return _sha16("|".join([source_id, content_hash, model, prompt_version, str(pass_no), digest]))


def _observation_id(rid, fact):
    return _sha16(rid + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False))


def _fact(kind, entity_type, entity_name, source_id, *, attribute=None, value=None,
          value_type=None, target_type=None, target_name=None, relation=None,
          quote="q", confidence=0.9):
    return {
        "kind": kind,
        "entity_type": entity_type,
        "entity_name": entity_name,
        "attribute": attribute,
        "value": value,
        "value_type": value_type,
        "target_type": target_type,
        "target_name": target_name,
        "relation": relation,
        "evidence": {
            "source_id": source_id,
            "location": None,
            "quote": quote,
            "confidence": confidence,
        },
    }


def _run(source_id, content_hash, pass_no, started_at, digest):
    rid = _run_id(source_id, content_hash, "m", "p", pass_no, digest)
    return {
        "run_id": rid,
        "kind": "extract",
        "source_id": source_id,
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


def _rel(src):
    return _fact("relationship", "action_item", "Report", src, relation="owned_by",
                 target_type="person", target_name="Ada")


def _attr(src):
    return _fact("attribute", "decision", "Case", src, attribute="thickness",
                 value="3 cm", value_type="string")


def test_ac_disc2_006_low_support_only():
    tool_root = _tool_root()
    fl = _fact_ledger_module(tool_root)

    r1 = _run("s", "h", 1, "2026-12-09T10:00:00Z", "d1")
    r2 = _run("s", "h", 2, "2026-12-09T10:00:01Z", "d2")
    ru = _run("u", "hu", 1, "2026-12-09T10:00:00Z", "du")

    p1 = _obs(r1, _rel("s"))
    p2 = _obs(r2, _rel("s"))
    p3 = _obs(r1, _fact("entity", "decision", "Ship", "s", quote="Ada said ship"))
    p4 = _obs(r2, _fact("entity", "decision", "Ship", "s", quote="ship it"))
    p5 = _obs(r1, _attr("s"))
    p6 = _obs(r2, _attr("s"))
    q1 = _obs(ru, _fact("entity", "risk", "Weak", "u", confidence=0.6, quote="w"))
    q2 = _obs(ru, _fact("entity", "risk", "Strong", "u", confidence=0.9))

    ledger = _make_ledger(fl, [r1, r2, ru], [p1, p2, p3, p4, p5, p6, q1, q2], [])
    current = {"s": "h", "u": "hu"}

    if tool_root is not None and (Path(tool_root) / "gen" / "fact-ledger").is_dir() \
            and not (Path.cwd() / "gen" / "fact-ledger").is_dir():
        detection = discrepancy_detector.detect(ledger, current, now=NOW, repo_root=str(tool_root))
    else:
        detection = discrepancy_detector.detect(ledger, current, now=NOW)

    expected_id = discrepancy_detector.discrepancy_id("low_support", "entity|risk|weak")
    assert expected_id == _sha16("low_support|entity|risk|weak")

    discrepancies = list(field(detection, "discrepancies"))
    assert len(discrepancies) == 1
    d = discrepancies[0]
    assert field(d, "discrepancy_id") == expected_id
    assert field(d, "kind") == "low_support"
    assert field(d, "claim_key") == "entity|risk|weak"
    assert field(d, "status") == "open"
    assert list(field(d, "values")) == ["true"]
    assert list(field(d, "observation_ids")) == [q1["observation_id"]]
    assert list(field(d, "source_ids")) == ["u"]
    assert field(d, "suggested_check") == 'One weak sighting (confidence 0.6). Confirm "w" in u.'
    assert field(d, "opened_at") == NOW

    values = [v for v in field(detection, "values")
              if field(v, "claim_key") == "attribute|decision|case|thickness"]
    assert len(values) == 1
    cv = values[0]
    assert field(cv, "claim_key") == "attribute|decision|case|thickness"
    assert field(cv, "value") == "3 cm"
    assert field(cv, "observations") == 2
    assert field(cv, "first_seen") == "2026-12-09T10:00:00Z"
    assert field(cv, "last_seen") == "2026-12-09T10:00:01Z"

    events = list(field(detection, "new_events"))
    assert len(events) == 1
    assert field(events[0], "action") == "opened"
    assert field(events[0], "discrepancy_id") == expected_id