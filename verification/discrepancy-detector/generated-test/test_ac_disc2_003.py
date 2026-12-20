# hotdocs-criterion: sha256:c089be0038ff96d4ece547515cbac8252b15ec8ed8f9e09ec81d8c7f26797912
import hashlib
import importlib.util
import os
import sys
from pathlib import Path

import discrepancy_detector


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


EVENT_KEYS = ("event_id", "at", "discrepancy_id", "action", "actor", "note", "value", "fingerprint")


def _fact_ledger_path(root):
    base = Path(root) / "gen" / "fact-ledger"
    flat = base / "fact_ledger.py"
    if flat.is_file():
        return flat
    pkg = base / "fact_ledger" / "__init__.py"
    if pkg.is_file():
        return pkg
    return None


def repo_root():
    candidates = [Path(os.getcwd())]
    module_file = Path(discrepancy_detector.__file__).resolve()
    for p in module_file.parents:
        if p.name == "gen":
            candidates.append(p.parent)
    candidates.extend(module_file.parents)
    for c in candidates:
        if _fact_ledger_path(c) is not None:
            return str(c)
    return os.getcwd()


def fact_ledger_module():
    path = _fact_ledger_path(repo_root())
    assert path is not None, "fact-ledger module not found"
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fact_ledger")


def sha16(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def evidence(conf):
    return {"source_id": "s", "location": None, "quote": "q", "confidence": conf}


def attr_fact(name, value, conf=0.9):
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
        "evidence": evidence(conf),
    }


def entity_fact(entity_type, name, conf=0.9):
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
        "evidence": evidence(conf),
    }


def rel_fact(conf=0.9):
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
        "evidence": evidence(conf),
    }


class Scenario:
    def __init__(self):
        fl = fact_ledger_module()
        self.fl = fl
        self.repo_root = repo_root()

        def make_run(pass_no, content_hash, started_at):
            digest = "digest-" + content_hash + "-" + str(pass_no)
            rid = fl.run_id("s", content_hash, "m", "p", pass_no, digest)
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

        self.r1 = make_run(1, "h1", "2026-12-09T10:00:00Z")
        self.r2 = make_run(2, "h1", "2026-12-09T10:00:01Z")
        self.r0 = make_run(1, "h0", "2026-12-01T10:00:00Z")
        self.runs = [self.r1, self.r2, self.r0]

        def make_obs(run, fact):
            rid = run["run_id"]
            return {
                "observation_id": fl.observation_id(rid, fact),
                "run_id": rid,
                "claim_key": fl.claim_key(fact),
                "fact": fact,
                "message_id": None,
            }

        self.obs = {
            "o0": make_obs(self.r0, attr_fact("Case thickness", "3 cm")),
            "o1": make_obs(self.r1, attr_fact("Case thickness", "2.5 cm")),
            "o2": make_obs(self.r2, attr_fact("case thickness", "2.5 cm")),
            "o3": make_obs(self.r1, entity_fact("action_item", "Write report")),
            "o4": make_obs(self.r1, attr_fact("Case thickness", "2 cm")),
            "o5": make_obs(self.r1, rel_fact()),
            "o6": make_obs(self.r2, rel_fact()),
            "o7": make_obs(self.r1, entity_fact("risk", "Yellow", 0.6)),
            "o8": make_obs(self.r2, entity_fact("risk", "Yellow", 0.6)),
            "o9": make_obs(self.r2, attr_fact("Case thickness", "4 cm")),
        }

        self.ck_attr = fl.claim_key(attr_fact("Case thickness", "2.5 cm"))
        self.ck_unstable = fl.claim_key(entity_fact("action_item", "Write report"))
        self.ck_sup = fl.claim_key(rel_fact())
        self.did_vc = sha16("value_conflict|" + self.ck_attr)
        self.did_unstable = sha16("unstable|" + self.ck_unstable)
        self.did_sup = sha16("superseded|" + self.ck_sup)

    def ledger(self, names, events):
        return self.fl.Ledger(
            runs=[dict(r) for r in self.runs],
            observations=[self.obs[n] for n in names],
            events=[dict(e) for e in events],
        )


def event_dict(event):
    return {k: field(event, k) for k in EVENT_KEYS}


def find_discrepancy(detection, did):
    found = [d for d in field(detection, "discrepancies") if field(d, "discrepancy_id") == did]
    assert len(found) == 1, found
    return found[0]


def find_claim(detection, ck):
    found = [c for c in field(detection, "claims") if field(c, "claim_key") == ck]
    assert len(found) == 1, found
    return found[0]


STEP1_NAMES = ["o0", "o1", "o2", "o3", "o4", "o5", "o6", "o7", "o8"]
STEP2_NAMES = ["o0", "o1", "o2", "o4", "o5", "o6", "o7", "o8"]
STEP3_NAMES = STEP2_NAMES + ["o9"]
CURRENT = {"s": "h1"}


def run_step1(sc):
    now = "2026-12-09T11:00:00Z"
    detection = discrepancy_detector.detect(
        sc.ledger(STEP1_NAMES, []), dict(CURRENT), now=now, repo_root=sc.repo_root
    )
    return detection, [event_dict(e) for e in field(detection, "new_events")]


def run_step2(sc, step1_events):
    resolved = {
        "event_id": sha16(sc.did_vc + "|resolved|2026-12-09T12:00:00Z"),
        "at": "2026-12-09T12:00:00Z",
        "discrepancy_id": sc.did_vc,
        "action": "resolved",
        "actor": "person:reviewer",
        "note": None,
        "value": "2.5 cm",
        "fingerprint": "2 cm|2.5 cm",
    }
    events = list(step1_events) + [resolved]
    now = "2026-12-09T13:00:00Z"
    detection = discrepancy_detector.detect(
        sc.ledger(STEP2_NAMES, events), dict(CURRENT), now=now, repo_root=sc.repo_root
    )
    return detection, events, [event_dict(e) for e in field(detection, "new_events")]


def test_ids_match_documented_formula():
    sc = Scenario()
    assert discrepancy_detector.discrepancy_id("value_conflict", sc.ck_attr) == sc.did_vc
    assert discrepancy_detector.discrepancy_id("unstable", sc.ck_unstable) == sc.did_unstable
    assert discrepancy_detector.discrepancy_id("superseded", sc.ck_sup) == sc.did_sup


def test_step1_new_events_opened_opened_accepted():
    sc = Scenario()
    _, events = run_step1(sc)
    now = "2026-12-09T11:00:00Z"
    assert [e["action"] for e in events] == ["opened", "opened", "accepted"]
    assert [e["discrepancy_id"] for e in events] == [sc.did_vc, sc.did_unstable, sc.did_sup]
    for e in events:
        assert e["actor"] == "rule:detector"
        assert e["at"] == now
        assert e["event_id"] == sha16(e["discrepancy_id"] + "|" + e["action"] + "|" + now)
    assert events[0]["fingerprint"] == "2 cm|2.5 cm"


def test_step2_resolved_kept_and_unstable_closed():
    sc = Scenario()
    _, step1_events = run_step1(sc)
    detection, _, events = run_step2(sc, step1_events)
    now = "2026-12-09T13:00:00Z"

    vc = find_discrepancy(detection, sc.did_vc)
    assert field(vc, "status") == "resolved"
    assert field(find_claim(detection, sc.ck_attr), "current_value") == "2.5 cm"

    assert len(events) == 1, events
    closed = events[0]
    assert closed["action"] == "closed"
    assert closed["discrepancy_id"] == sc.did_unstable
    assert closed["note"] == "no longer observed"
    assert closed["fingerprint"] is None
    assert closed["actor"] == "rule:detector"
    assert closed["at"] == now
    assert closed["event_id"] == sha16(sc.did_unstable + "|closed|" + now)


def test_step3_new_value_reopens_value_conflict():
    sc = Scenario()
    _, step1_events = run_step1(sc)
    _, step2_ledger_events, step2_new = run_step2(sc, step1_events)
    events = list(step2_ledger_events) + list(step2_new)
    now = "2026-12-09T14:00:00Z"
    detection = discrepancy_detector.detect(
        sc.ledger(STEP3_NAMES, events), dict(CURRENT), now=now, repo_root=sc.repo_root
    )

    vc = find_discrepancy(detection, sc.did_vc)
    assert field(vc, "status") == "open"
    assert list(field(vc, "values")) == ["2 cm", "2.5 cm", "4 cm"]
    assert field(vc, "opened_at") == now

    new_events = [event_dict(e) for e in field(detection, "new_events")]
    reopened = [e for e in new_events if e["discrepancy_id"] == sc.did_vc and e["action"] == "reopened"]
    assert len(reopened) == 1, new_events