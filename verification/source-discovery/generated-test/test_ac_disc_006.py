# hotdocs-criterion: sha256:92e3e7977f91618b1cf184d6c2cd6842e46a51e62fc5cadcae949ab54ce3d47b
import importlib.util
import json
import os
import sys
from pathlib import Path

import source_discovery


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _fp_records_path():
    candidates = []
    repo_gen = Path(os.getcwd()) / "gen" / "fp-records"
    candidates.append(repo_gen)
    for parent in Path(source_discovery.__file__).resolve().parents:
        if parent.name == "gen":
            candidates.append(parent / "fp-records")
            break
    for base in candidates:
        flat = base / "fp_records.py"
        if flat.is_file():
            return flat.resolve()
        pkg = base / "fp_records" / "__init__.py"
        if pkg.is_file():
            return pkg.resolve()
    raise AssertionError("could not locate fp-records module")


def _fp_records():
    path = _fp_records_path()
    existing = sys.modules.get("fp_records")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path:
            return existing
    return load_module(str(path), "fp_records")


def test_save_state_then_compare_reports_all_unchanged(tmp_path):
    fp_records = _fp_records()

    sources_dir = tmp_path / "ws"
    sources_dir.mkdir()
    b_file = sources_dir / "b.csv"
    a_file = sources_dir / "a.csv"
    b_file.write_text("x\n2\n", encoding="utf-8")
    a_file.write_text("x\n1\n", encoding="utf-8")

    hash_b = "2" * 64
    hash_a = "1" * 64

    sources = [
        fp_records.Source(
            source_id="b.csv",
            kind="table",
            path=str(b_file.resolve()),
            content_hash=hash_b,
            media_type="text/csv",
            meta={},
        ),
        fp_records.Source(
            source_id="a.csv",
            kind="table",
            path=str(a_file.resolve()),
            content_hash=hash_a,
            media_type="text/csv",
            meta={},
        ),
    ]

    run_dir = tmp_path / "run"
    assert not run_dir.exists()
    state_path = run_dir / "state.json"

    source_discovery.save_state(sources, str(state_path))

    assert state_path.is_file()
    text = state_path.read_bytes().decode("utf-8")
    expected = json.dumps({"a.csv": hash_a, "b.csv": hash_b}, indent=2, sort_keys=True) + "\n"
    assert text == expected

    result = source_discovery.compare(sources, str(state_path))

    assert list(field(result, "unchanged")) == ["a.csv", "b.csv"]
    assert list(field(result, "new")) == []
    assert list(field(result, "changed")) == []
    assert list(field(result, "removed")) == []