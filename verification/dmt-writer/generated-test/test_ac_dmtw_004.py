# hotdocs-criterion: sha256:765311d3e07dec0584532fd340c18d717cc11dad2ee7d4cf7e7afebf25130562
import importlib.util
import os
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
    return next(
        p for p in Path(dmt_writer.__file__).resolve().parents if p.name == "gen"
    )


def _tool_root():
    return str(_gen_dir().parent)


def _fp_records():
    base = _gen_dir() / "fp-records"
    flat = base / "fp_records.py"
    path = flat if flat.is_file() else base / "fp_records" / "__init__.py"
    existing = sys.modules.get("fp_records")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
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


def _dangling_model():
    fp = _fp_records()
    return fp.model_from_dict(
        {
            "entity_types": [
                {
                    "name": "orders",
                    "description": "An order.",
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


def test_write_project_unknown_target_raises_and_writes_nothing(tmp_path):
    model = _one_entity_model()
    project_dir = tmp_path / "proj"
    project_dir.mkdir()

    with pytest.raises(dmt_writer.WriteError) as excinfo:
        dmt_writer.write_project(
            model,
            str(project_dir),
            "mysql",
            "/w/f.duckdb",
            "",
            repo_root=_tool_root(),
        )

    assert isinstance(excinfo.value, ValueError)
    assert "mysql" in str(excinfo.value)
    files = [p for p in project_dir.rglob("*") if p.is_file()]
    assert files == []


def test_model_document_relationship_to_missing_entity_raises(tmp_path):
    model = _dangling_model()

    with pytest.raises(dmt_writer.WriteError) as excinfo:
        dmt_writer.model_document(model, "main", repo_root=_tool_root())

    assert "ghosts" in str(excinfo.value)


def test_profile_document_bad_postgres_url_raises():
    with pytest.raises(dmt_writer.WriteError):
        dmt_writer.profile_document("postgres", "/w/f.duckdb", "not a url")