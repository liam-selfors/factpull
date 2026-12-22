# hotdocs-criterion: sha256:b9e95f60897c7a25ddec176345bf6aebb560024280a2d769f599dff5368922af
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


def _fp_records():
    gen = next(p for p in Path(dmt_writer.__file__).resolve().parents if p.name == "gen")
    base = gen / "fp-records"
    flat = base / "fp_records.py"
    path = flat if flat.is_file() else base / "fp_records" / "__init__.py"
    existing = sys.modules.get("fp_records")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fp_records")


def _model(fpr):
    field = fpr.Field(name="id", type="integer", nullable=False)
    entity = fpr.EntityType(name="t", primary_key=["id"], fields=[field])
    return fpr.LogicalModel(entity_types=[entity])


def test_ac_dmtw_003_write_project_duckdb(tmp_path, monkeypatch):
    # Run from a directory without gen/, so dependency loading falls back to
    # the tool's own copy, the same file loaded above.
    monkeypatch.chdir(tmp_path)
    fpr = _fp_records()
    model = _model(fpr)

    project_dir = "out/model"
    models_dir = tmp_path / "out" / "model" / "models"
    models_dir.mkdir(parents=True)
    old = models_dir / "factpull_old.yml"
    keep = models_dir / "keep.yml"
    old.write_text("version: 1\nentities: []\n", encoding="utf-8")
    keep.write_text("keep: true\n", encoding="utf-8")

    result = dmt_writer.write_project(model, project_dir, "duckdb", "/w/f.duckdb", "")

    root = tmp_path / "out" / "model"
    expected = [
        root / "dmt_project.yml",
        root / "profiles.yml",
        root / "models" / "factpull.yml",
    ]
    result = list(result)
    assert len(result) == 3
    for got, want in zip(result, expected):
        assert isinstance(got, str)
        assert os.path.isabs(got)
        assert os.path.realpath(got) == os.path.realpath(str(want))

    project_text = Path(result[0]).read_text(encoding="utf-8")
    assert yaml.safe_load(project_text) == {
        "name": "factpull_model",
        "version": "1.0.0",
        "config-version": 1,
        "profile": "factpull",
        "model-paths": ["models"],
        "defaults": {"schema": "main"},
    }

    assert Path(result[1]).is_file()

    doc = dmt_writer.model_document(model, "main")
    model_text = Path(result[2]).read_text(encoding="utf-8")
    assert yaml.safe_load(model_text) == doc
    assert model_text == yaml.safe_dump(
        doc, sort_keys=False, allow_unicode=True, default_flow_style=False
    )

    assert not old.exists()
    assert keep.exists()