# hotdocs-criterion: sha256:df0aee0995b8462a7a410582222cd0486acd9d35aa52b90399899f9ca8ebe04a
import importlib.util
import os
import sys
from pathlib import Path

import yaml

import dmt_writer


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _fp_records_path():
    local = Path(os.getcwd()) / "gen" / "fp-records"
    if local.is_dir():
        base = local
    else:
        gen = next(
            p for p in Path(dmt_writer.__file__).resolve().parents if p.name == "gen"
        )
        base = gen / "fp-records"
    flat = base / "fp_records.py"
    if flat.is_file():
        return flat
    return base / "fp_records" / "__init__.py"


def _load_fp_records():
    path = _fp_records_path().resolve()
    existing = sys.modules.get("fp_records")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path:
            return existing
    return load_module(str(path), "fp_records")


def _build_model():
    fp_records = _load_fp_records()
    id_field = fp_records.Field(name="id", type="integer", nullable=False)
    entity = fp_records.EntityType(name="t", primary_key=["id"], fields=[id_field])
    return fp_records.LogicalModel(entity_types=[entity])


def _norm(p):
    return str(Path(p).resolve())


def test_write_project_writes_files_and_removes_stale_factpull_yml(tmp_path):
    model = _build_model()

    project_dir = tmp_path / "out" / "model"
    models_dir = project_dir / "models"
    models_dir.mkdir(parents=True)
    old_file = models_dir / "factpull_old.yml"
    keep_file = models_dir / "keep.yml"
    old_file.write_text("version: 1\nentities: []\n", encoding="utf-8")
    keep_file.write_text("keep: true\n", encoding="utf-8")

    result = dmt_writer.write_project(
        model, str(project_dir), "duckdb", "/w/f.duckdb", ""
    )

    result = list(result)
    assert len(result) == 3
    for p in result:
        assert os.path.isabs(str(p))

    expected = [
        project_dir / "dmt_project.yml",
        project_dir / "profiles.yml",
        models_dir / "factpull.yml",
    ]
    assert [_norm(p) for p in result] == [_norm(p) for p in expected]

    with open(expected[0], "r", encoding="utf-8") as fh:
        project_doc = yaml.safe_load(fh.read())
    assert project_doc == {
        "name": "factpull_model",
        "version": "1.0.0",
        "config-version": 1,
        "profile": "factpull",
        "model-paths": ["models"],
        "defaults": {"schema": "main"},
    }

    expected_model_doc = dmt_writer.model_document(model, "main")

    with open(expected[2], "r", encoding="utf-8", newline="") as fh:
        model_text = fh.read()
    assert yaml.safe_load(model_text) == expected_model_doc
    assert model_text == yaml.safe_dump(
        expected_model_doc,
        sort_keys=False,
        allow_unicode=True,
        default_flow_style=False,
    )

    assert not old_file.exists()
    assert keep_file.exists()