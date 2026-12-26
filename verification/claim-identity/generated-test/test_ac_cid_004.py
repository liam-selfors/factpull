# hotdocs-criterion: sha256:b5f81499b259399a21a1f21e746da6fae507d8b8aa8a4e9cb64105125d611c6b
import dataclasses
import hashlib
import importlib.util
import json
import os
import sys
import time
from pathlib import Path

import claim_identity


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _starts():
    starts = []
    try:
        starts.append(Path(claim_identity.__file__).resolve())
    except Exception:
        pass
    starts.append(Path(__file__).resolve())
    starts.append(Path.cwd().resolve() / "x")
    return starts


def _locate_fact_ledger():
    """Return (module_path, repo_root) for fact-ledger, or (None, None)."""
    for start in _starts():
        for p in start.parents:
            gens = [p] if p.name == "gen" else [p / "gen"]
            for g in gens:
                base = g / "fact-ledger"
                flat = base / "fact_ledger.py"
                pkg = base / "fact_ledger" / "__init__.py"
                if flat.is_file():
                    return flat, str(g.parent)
                if pkg.is_file():
                    return pkg, str(g.parent)
    return None, None


def _fact_ledger_module():
    path, root = _locate_fact_ledger()
    if path is None:
        return None, None
    existing = sys.modules.get("fact_ledger")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing, root
        except Exception:
            pass
    return load_module(str(path), "fact_ledger"), root


@dataclasses.dataclass(eq=True)
class _LocalLedger:
    runs: list
    observations: list
    events: list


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
                 _normalize(fact["relation"]), fact["target_type"],
                 _normalize(fact["target_name"])]
    return "|".join(parts)


def _run_id(source_id, content_hash, model, prompt_version, pass_no, output_digest):
    text = "|".join([source_id, content_hash, model, prompt_version, str(pass_no), output_digest])
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _observation_id(run_id, fact):
    text = run_id + "|" + json.dumps(fact, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _evidence(source_id, start, end, quote):
    return {
        "source_id": source_id,
        "location": {"start": start, "end": end},
        "quote": quote,
        "confidence": 0.9,
    }


def _entity(entity_type, name, source_id, start, end):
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
        "evidence": _evidence(source_id, start, end, name),
    }


def _attribute(entity_type, name, attribute, value, source_id, start, end):
    return {
        "kind": "attribute",
        "entity_type": entity_type,
        "entity_name": name,
        "attribute": attribute,
        "value": value,
        "value_type": "integer",
        "target_type": None,
        "target_name": None,
        "relation": None,
        "evidence": _evidence(source_id, start, end, name + " " + attribute),
    }


def _run(source_id, n):
    content_hash = "c" * 64
    model = "model-x"
    prompt_version = "p1"
    output_digest = "digest-" + str(n)
    rid = _run_id(source_id, content_hash, model, prompt_version, 1, output_digest)
    return {
        "run_id": rid,
        "kind": "extract",
        "source_id": source_id,
        "content_hash": content_hash,
        "model": model,
        "prompt_version": prompt_version,
        "pass_no": 1,
        "output_digest": output_digest,
        "started_at": "2026-01-0" + str(n) + "T00:00:00Z",
    }


def _obs(run, fact, n):
    return {
        "observation_id": _observation_id(run["run_id"], fact),
        "run_id": run["run_id"],
        "claim_key": _claim_key(fact),
        "fact": fact,
        "message_id": "m" + str(n),
    }


def _build(ledger_cls):
    r1 = _run("s", 1)
    r2 = _run("s", 2)
    r3 = _run("t", 3)
    r4 = _run("s", 4)
    o1 = _obs(r1, _entity("decision", "jog dial for volume", "s", 0, 25), 1)
    o2 = _obs(r1, _entity("decision", "battery life", "s", 40, 60), 2)
    o3 = _obs(r2, _entity("decision", "jog dial for volume", "s", 0, 25), 3)
    o4 = _obs(r2, _attribute("decision", "battery life", "hours", 10, "s", 40, 60), 4)
    o5 = _obs(r3, _entity("decision", "jog dial for volume", "t", 0, 25), 5)
    o6 = _obs(r3, _entity("decision", "charging port", "t", 30, 50), 6)
    o7 = _obs(r4, _entity("decision", "jog-dial for volume level", "s", 0, 30), 7)
    six = [o1, o2, o3, o4, o5, o6]
    ids = [o["observation_id"] for o in six + [o7]]
    assert len(set(ids)) == 7
    ledger = ledger_cls(runs=[r1, r2, r3], observations=list(six), events=[])
    extended = ledger_cls(runs=[r1, r2, r3, r4], observations=list(six) + [o7], events=[])
    return ledger, extended, [o["observation_id"] for o in six], o7["observation_id"]


def _assign(ledger, ledger_dir, root):
    if root is None:
        return claim_identity.assign(ledger, ledger_dir)
    return claim_identity.assign(ledger, ledger_dir, repo_root=root)


def test_ac_cid_004(tmp_path):
    fl, root = _fact_ledger_module()
    ledger_cls = getattr(fl, "Ledger", None) if fl is not None else None
    if ledger_cls is None:
        ledger_cls = _LocalLedger
    ledger, extended, six_ids, o7_id = _build(ledger_cls)

    d1 = tmp_path / "d1"
    d2 = tmp_path / "d2"
    d1.mkdir()
    d2.mkdir()
    f1 = d1 / claim_identity.FILE
    f2 = d2 / claim_identity.FILE

    res1 = _assign(ledger, str(d1), root)
    res2 = _assign(ledger, str(d2), root)
    assert res1 == res2
    bytes1 = f1.read_bytes()
    assert bytes1 == f2.read_bytes()
    ids1 = field(res1, "ids")
    assert set(ids1) == set(six_ids)

    mtime1 = os.stat(f1).st_mtime_ns
    time.sleep(0.05)
    res3 = _assign(ledger, str(d1), root)
    assert res3 == res1
    assert f1.read_bytes() == bytes1
    assert os.stat(f1).st_mtime_ns == mtime1

    first_lines = bytes1.decode("utf-8").splitlines(keepends=True)
    assert len(first_lines) == 6

    res4 = _assign(extended, str(d1), root)
    lines = f1.read_bytes().decode("utf-8").splitlines(keepends=True)
    assert lines[:6] == first_lines
    ids4 = field(res4, "ids")
    for oid in six_ids:
        assert ids4[oid] == ids1[oid]
    assert ids4[o7_id] == ids4[six_ids[0]]