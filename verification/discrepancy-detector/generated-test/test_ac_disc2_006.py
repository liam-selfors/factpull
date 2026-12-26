# hotdocs-criterion: sha256:7cf85878bc17603829807812914f891336346d53d844910ae6a13c2204d5cc11
import hashlib
import importlib.util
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


def _tool_root():
    gen = next(p for p in Path(discrepancy_detector.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def _fact_ledger():
    root = _tool_root()
    base = root / "gen" / "fact-ledger"
    flat = base / "fact_ledger.py"
    path = flat if flat.is_file() else base / "fact_ledger" / "__init__.py"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fact_ledger")


def _fact(kind, entity_type, entity_name, source_id, quote, confidence,
          attribute=None, value=None, value_type=None,
          target_type=None, target_name=None, relation=None):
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


def test_ac_disc2_006_low_support_only_for_single_weak_sighting():
    fl = _fact_ledger()

    def make_run(source_id, content_hash, pass_no, started_at, digest):
        rid = fl.run_id(source_id, content_hash, "m", "p", pass_no, digest)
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

    r1 = make_run("s", "h", 1, "2026-12-09T10:00:00Z", "d1")
    r2 = make_run("s", "h", 2, "2026-12-09T10:00:01Z", "d2")
    ru = make_run("u", "hu", 1, "2026-12-09T10:00:00Z", "du")

    def make_obs(run, fact):
        return {
            "observation_id": fl.observation_id(run["run_id"], fact),
            "run_id": run["run_id"],
            "claim_key": fl.claim_key(fact),
            "fact": fact,
            "message_id": None,
        }

    def rel(src):
        return _fact("relationship", "action_item", "Report", src, "q", 0.9,
                     relation="owned_by", target_type="person", target_name="Ada")

    def attr(src):
        return _fact("attribute", "decision", "Case", src, "q", 0.9,
                     attribute="thickness", value="3 cm", value_type="string")

    p1 = make_obs(r1, rel("s"))
    p2 = make_obs(r2, rel("s"))
    p3 = make_obs(r1, _fact("entity", "decision", "Ship", "s", "Ada said ship", 0.9))
    p4 = make_obs(r2, _fact("entity", "decision", "Ship", "s", "ship it", 0.9))
    p5 = make_obs(r1, attr("s"))
    p6 = make_obs(r2, attr("s"))
    q1 = make_obs(ru, _fact("entity", "risk", "Weak", "u", "w", 0.6))
    q2 = make_obs(ru, _fact("entity", "risk", "Strong", "u", "q", 0.9))

    ledger = fl.Ledger(runs=[r1, r2, ru],
                       observations=[p1, p2, p3, p4, p5, p6, q1, q2],
                       events=[])
    current = {"s": "h", "u": "hu"}

    detection = discrepancy_detector.detect(
        ledger, current, now="2026-12-09T11:00:00Z", repo_root=str(_tool_root()))

    expected_id = discrepancy_detector.discrepancy_id("low_support", "entity|risk|weak")
    assert expected_id == hashlib.sha256(
        "low_support|entity|risk|weak".encode("utf-8")).hexdigest()[:16]

    discrepancies = list(field(detection, "discrepancies"))
    assert len(discrepancies) == 1, discrepancies
    d = discrepancies[0]
    assert field(d, "discrepancy_id") == expected_id
    assert field(d, "kind") == "low_support"
    assert field(d, "claim_key") == "entity|risk|weak"
    assert field(d, "status") == "open"
    assert list(field(d, "values")) == ["true"]
    assert list(field(d, "observation_ids")) == [q1["observation_id"]]
    assert list(field(d, "source_ids")) == ["u"]
    assert field(d, "suggested_check") == 'One weak sighting (confidence 0.6). Confirm "w" in u.'
    assert field(d, "opened_at") == "2026-12-09T11:00:00Z"

    key = "attribute|decision|case|thickness"
    matches = [v for v in field(detection, "values") if field(v, "claim_key") == key]
    assert len(matches) == 1, matches
    cv = matches[0]
    assert field(cv, "claim_key") == key
    assert field(cv, "value") == "3 cm"
    assert field(cv, "observations") == 2
    assert field(cv, "first_seen") == "2026-12-09T10:00:00Z"
    assert field(cv, "last_seen") == "2026-12-09T10:00:01Z"

    events = list(field(detection, "new_events"))
    assert len(events) == 1, events
    assert field(events[0], "action") == "opened"
    assert field(events[0], "discrepancy_id") == expected_id