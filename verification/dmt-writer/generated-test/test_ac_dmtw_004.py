# hotdocs-criterion: sha256:b31ce4758b20c256f6c0ae30775fd7516364a2465b5e9f875dd810a936df441e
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
    return next(p for p in Path(dmt_writer.__file__).resolve().parents if p.name == "gen")


def _repo_root():
    return str(_gen_dir().parent)


def _fp_records():
    base = _gen_dir() / "fp-records"
    flat = base / "fp_records.py"
    path = flat if flat.is_file() else base / "fp_records" / "__init__.py"
    existing = sys.modules.get("fp_records")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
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
                        },
                        {
                            "name": "email",
                            "type": "string(320)",
                            "nullable": True,
                            "description": "",
                            "accepted_values": None,
                        },
                    ],
                    "source_ids": ["sources/customers.csv"],
                }
            ],
            "relationships": [],
        }
    )


def _ghost_model():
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


def _files_under(root):
    found = []
    for dirpath, _dirnames, filenames in os.walk(root):
        for name in filenames:
            found.append(os.path.join(dirpath, name))
    return found


def test_unknown_target_raises_and_writes_nothing(tmp_path):
    model = _one_entity_model()
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    assert _files_under(str(project_dir)) == []

    with pytest.raises(dmt_writer.WriteError) as excinfo:
        dmt_writer.write_project(
            model, str(project_dir), "mysql", "/w/f.duckdb", "", repo_root=_repo_root()
        )

    assert isinstance(excinfo.value, ValueError)
    assert "mysql" in str(excinfo.value)
    assert _files_under(str(project_dir)) == []


def test_relationship_to_missing_entity_type_raises():
    model = _ghost_model()

    with pytest.raises(dmt_writer.WriteError) as excinfo:
        dmt_writer.model_document(model, "main", repo_root=_repo_root())

    assert "ghosts" in str(excinfo.value)


def test_unparseable_postgres_url_raises():
    with pytest.raises(dmt_writer.WriteError):
        dmt_writer.profile_document("postgres", "/w/f.duckdb", "not a url")