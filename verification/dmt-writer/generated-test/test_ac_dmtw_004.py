# hotdocs-criterion: sha256:627e1433fe3f8b5f20360f482f85de31efa455de1a1aa1e3bacd48353dbdb612
"""AC-DMTW-004: WriteError is raised for each listed error case, before any file is written."""

import importlib.util
import sys
from pathlib import Path

import pytest

import dmt_writer


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(p for p in Path(dmt_writer.__file__).resolve().parents if p.name == "gen")


def _repo_root():
    return str(_gen_dir().parent)


def _fp_records():
    base = _gen_dir() / "fp-records"
    flat = base / "fp_records.py"
    path = flat if flat.is_file() else base / "fp_records" / "__init__.py"
    existing = sys.modules.get("fp_records")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fp_records")


def _one_entity_model():
    fp = _fp_records()
    return fp.model_from_dict(
        {
            "entity_types": [
                {
                    "name": "customer",
                    "description": "A customer.",
                    "primary_key": ["customer_id"],
                    "fields": [
                        {
                            "name": "customer_id",
                            "type": "bigint",
                            "nullable": False,
                            "description": "",
                            "accepted_values": None,
                        }
                    ],
                    "source_ids": [],
                }
            ],
            "relationships": [],
        }
    )


def _model_with_ghost_relationship():
    fp = _fp_records()
    return fp.model_from_dict(
        {
            "entity_types": [
                {
                    "name": "orders",
                    "description": "Orders.",
                    "primary_key": ["order_id"],
                    "fields": [
                        {
                            "name": "order_id",
                            "type": "bigint",
                            "nullable": False,
                            "description": "",
                            "accepted_values": None,
                        },
                        {
                            "name": "ghost_id",
                            "type": "bigint",
                            "nullable": True,
                            "description": "",
                            "accepted_values": None,
                        },
                    ],
                    "source_ids": [],
                }
            ],
            "relationships": [
                {
                    "name": "orders_ghost",
                    "from_entity": "orders",
                    "from_fields": ["ghost_id"],
                    "to_entity": "ghosts",
                    "to_fields": ["ghost_id"],
                    "nullable": True,
                }
            ],
        }
    )


def test_unknown_target_raises_and_writes_nothing(tmp_path):
    model = _one_entity_model()
    project_dir = tmp_path / "project"
    project_dir.mkdir()

    with pytest.raises(dmt_writer.WriteError) as excinfo:
        dmt_writer.write_project(
            model, str(project_dir), "mysql", "/w/f.duckdb", "", repo_root=_repo_root()
        )

    assert isinstance(excinfo.value, ValueError)
    assert "mysql" in str(excinfo.value)
    files = [p for p in project_dir.rglob("*") if p.is_file()]
    assert files == []


def test_relationship_to_missing_entity_raises():
    model = _model_with_ghost_relationship()

    with pytest.raises(dmt_writer.WriteError) as excinfo:
        dmt_writer.model_document(model, "main", repo_root=_repo_root())

    assert "ghosts" in str(excinfo.value)


def test_unparseable_postgres_url_raises():
    with pytest.raises(dmt_writer.WriteError):
        dmt_writer.profile_document("postgres", "/w/f.duckdb", "not a url")