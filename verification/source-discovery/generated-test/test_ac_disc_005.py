# hotdocs-criterion: sha256:48e2db70be60400ea833eb6487fe1123807d5ca5eb4377903ace652b4838271d
"""AC-DISC-005: compare() classifies sources as new/changed/unchanged/removed."""

import importlib.util
import json
import os
import sys
from pathlib import Path

import source_discovery


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _fp_records():
    gen = next(
        p for p in Path(source_discovery.__file__).resolve().parents if p.name == "gen"
    )
    base = gen / "fp-records"
    flat = base / "fp_records.py"
    path = flat if flat.is_file() else base / "fp_records" / "__init__.py"
    existing = sys.modules.get("fp_records")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fp_records")


def _make_sources(tmp_path):
    fp_records = _fp_records()
    sources = []
    for name, digit in (("a.csv", "1"), ("b.csv", "2"), ("c.csv", "3")):
        file_path = tmp_path / name
        file_path.write_text("x\n", encoding="utf-8")
        sources.append(
            fp_records.source_from_dict(
                {
                    "source_id": name,
                    "kind": "table",
                    "path": str(file_path.resolve()).replace(os.sep, "/"),
                    "content_hash": digit * 64,
                    "media_type": "text/csv",
                    "meta": {},
                }
            )
        )
    return sources


def _assert_result(result, new, changed, unchanged, removed):
    assert list(field(result, "new")) == new
    assert list(field(result, "changed")) == changed
    assert list(field(result, "unchanged")) == unchanged
    assert list(field(result, "removed")) == removed


def test_compare_classifies_against_state_file(tmp_path):
    sources = _make_sources(tmp_path)
    state_path = tmp_path / "state" / "state.json"
    state_path.parent.mkdir(parents=True)
    state = {"a.csv": "1" * 64, "b.csv": "9" * 64, "old.csv": "4" * 64}
    state_path.write_text(
        json.dumps(state, sort_keys=True, indent=2) + "\n", encoding="utf-8"
    )

    result = source_discovery.compare(sources, str(state_path))

    _assert_result(
        result,
        new=["c.csv"],
        changed=["b.csv"],
        unchanged=["a.csv"],
        removed=["old.csv"],
    )
    expected = source_discovery.ScanResult(
        new=["c.csv"], changed=["b.csv"], unchanged=["a.csv"], removed=["old.csv"]
    )
    assert result == expected


def test_compare_missing_state_file_makes_all_new(tmp_path):
    sources = _make_sources(tmp_path)
    state_path = tmp_path / "does-not-exist" / "state.json"
    assert not state_path.exists()

    result = source_discovery.compare(sources, str(state_path))

    _assert_result(
        result,
        new=["a.csv", "b.csv", "c.csv"],
        changed=[],
        unchanged=[],
        removed=[],
    )