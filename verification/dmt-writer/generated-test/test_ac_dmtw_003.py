# hotdocs-criterion: sha256:c4df6ccc2028dcd4519bee93000f6c8045e112a39dc072a7aa00bddfea8e53f4
import importlib.util
import os
import sys
from pathlib import Path

import yaml

import dmt_writer


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _fp_records_path():
    candidates = []
    repo_gen = Path(os.getcwd()) / "gen" / "fp-records"
    if repo_gen.is_dir():
        candidates.append(repo_gen)
    tool_gen = next(
        (p for p in Path(dmt_writer.__file__).resolve().parents if p.name == "gen"),
        None,
    )
    if tool_gen is not None:
        candidates.append(tool_gen / "fp-records")
    for base in candidates:
        flat = base / "fp_records.py"
        if flat.is_file():
            return flat
        pkg = base / "fp_records" / "__init__.py"
        if pkg.is_file():
            return pkg
    raise AssertionError("fp-records module not found")


def _load_fp_records():
    path = _fp_records_path()
    existing = sys.modules.get("fp_records")
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "fp_records")


def _build_model():
    fp = _load_fp_records()
    field = fp.Field(name="id", type="integer", nullable=False)
    entity = fp.EntityType(name="t", primary_key=["id"], fields=[field])
    return fp.LogicalModel(entity_types=[entity])


def test_write_project_writes_files_and_removes_stale_factpull_ymls(tmp_path):
    model = _build_model()

    project_dir = tmp_path / "out" / "model"
    models_dir = project_dir / "models"
    models_dir.mkdir(parents=True)
    old_file = models_dir / "factpull_old.yml"
    keep_file = models_dir / "keep.yml"
    old_file.write_text("version: 1\n", encoding="utf-8")
    keep_file.write_text("keep: true\n", encoding="utf-8")

    result = dmt_writer.write_project(
        model, str(project_dir), "duckdb", "/w/f.duckdb", ""
    )

    result = list(result)
    assert len(result) == 3
    expected = [
        project_dir / "dmt_project.yml",
        project_dir / "profiles.yml",
        project_dir / "models" / "factpull.yml",
    ]
    for got, want in zip(result, expected):
        assert os.path.isabs(str(got))
        assert os.path.realpath(str(got)) == os.path.realpath(str(want))

    with open(expected[0], encoding="utf-8") as fh:
        project_doc = yaml.safe_load(fh.read())
    assert project_doc == {
        "name": "factpull_model",
        "version": "1.0.0",
        "config-version": 1,
        "profile": "factpull",
        "model-paths": ["models"],
        "defaults": {"schema": "main"},
    }

    expected_doc = dmt_writer.model_document(model, "main")
    with open(expected[2], encoding="utf-8") as fh:
        model_text = fh.read()
    assert yaml.safe_load(model_text) == expected_doc
    assert model_text == yaml.safe_dump(
        expected_doc,
        sort_keys=False,
        allow_unicode=True,
        default_flow_style=False,
    )

    assert not old_file.exists()
    assert keep_file.exists()