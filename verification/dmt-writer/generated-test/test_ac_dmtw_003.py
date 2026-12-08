# hotdocs-criterion: sha256:b20d4d49c8b470c46c6b9990c2aa219ab1bbd4e965486c3d383c263a4c75d519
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
    if (base / "fp_records.py").is_file():
        path = base / "fp_records.py"
    else:
        path = base / "fp_records" / "__init__.py"
    existing = sys.modules.get("fp_records")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fp_records")


def _build_model():
    fp_records = _fp_records()
    return fp_records.model_from_dict(
        {
            "entity_types": [
                {
                    "name": "t",
                    "primary_key": ["id"],
                    "fields": [
                        {"name": "id", "type": "integer", "nullable": False},
                    ],
                }
            ],
            "relationships": [],
        }
    )


def test_ac_dmtw_003_write_project_files_and_cleanup(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    model = _build_model()

    project_dir = tmp_path / "out" / "model"
    models_dir = project_dir / "models"
    models_dir.mkdir(parents=True)
    old = models_dir / "factpull_old.yml"
    keep = models_dir / "keep.yml"
    old.write_text("old: true\n", encoding="utf-8")
    keep.write_text("keep: true\n", encoding="utf-8")

    result = dmt_writer.write_project(model, str(project_dir), "duckdb", "/w/f.duckdb", "")

    assert isinstance(result, list)
    assert len(result) == 3
    for p in result:
        assert os.path.isabs(p)
    expected = [
        project_dir / "dmt_project.yml",
        project_dir / "profiles.yml",
        models_dir / "factpull.yml",
    ]
    assert [os.path.realpath(p) for p in result] == [os.path.realpath(str(e)) for e in expected]

    project_doc = yaml.safe_load((project_dir / "dmt_project.yml").read_text(encoding="utf-8"))
    assert project_doc == {
        "name": "factpull_model",
        "version": "1.0.0",
        "config-version": 1,
        "profile": "factpull",
        "model-paths": ["models"],
        "defaults": {"schema": "main"},
    }

    expected_model_doc = dmt_writer.model_document(model, "main")
    model_text = (models_dir / "factpull.yml").read_text(encoding="utf-8")
    assert yaml.safe_load(model_text) == expected_model_doc
    assert model_text == yaml.safe_dump(
        expected_model_doc,
        sort_keys=False,
        allow_unicode=True,
        default_flow_style=False,
    )

    assert not old.exists()
    assert keep.exists()