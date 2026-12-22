# hotdocs-criterion: sha256:d7769a17761f91cbf8301cb4108cecb705cb715520d712d884fbeb3f2bee1a56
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


def _tool_gen():
    return next(p for p in Path(dmt_writer.__file__).resolve().parents if p.name == "gen")


def _tool_root():
    return str(_tool_gen().parent)


def _fp_records():
    base = _tool_gen() / "fp-records"
    flat = base / "fp_records.py"
    path = flat if flat.is_file() else base / "fp_records" / "__init__.py"
    resolved = str(path.resolve())
    existing = sys.modules.get("fp_records")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and str(Path(existing_file).resolve()) == resolved:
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


def test_unknown_target_raises_and_writes_nothing(tmp_path):
    model = _one_entity_model()
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    with pytest.raises(dmt_writer.WriteError) as excinfo:
        dmt_writer.write_project(
            model, str(project_dir), "mysql", "/w/f.duckdb", "", repo_root=_tool_root()
        )
    assert "mysql" in str(excinfo.value)
    files = [p for p in project_dir.rglob("*") if p.is_file()]
    assert files == []


def test_relationship_to_missing_entity_raises():
    model = _ghost_model()
    with pytest.raises(dmt_writer.WriteError) as excinfo:
        dmt_writer.model_document(model, "main", repo_root=_tool_root())
    assert "ghosts" in str(excinfo.value)


def _bad_urls():
    urls = [
        "not a url",
        "postgresql://app@h/crm?sslmode=require",
        "postgresql://app@h/crm#x",
        "postgresql://app@h/a/b",
    ]
    for p in ["hunter#2", "hunter/2", "hunter?2", "hunter@2"]:
        urls.append("postgresql://app:" + p + "@h/crm")
    return urls


@pytest.mark.parametrize("url", _bad_urls())
def test_bad_postgres_url_raises_without_password(url):
    with pytest.raises(dmt_writer.WriteError) as excinfo:
        dmt_writer.profile_document("postgres", "/w/f.duckdb", url)
    assert "hunter" not in str(excinfo.value)
    assert all("hunter" not in str(a) for a in excinfo.value.args)


def test_percent_encoded_password_is_accepted_and_not_copied():
    url = "postgresql://app:" + "hunter%232" + "@h/crm"
    result = dmt_writer.profile_document("postgres", "/w/f.duckdb", url)
    assert "hunter" not in str(result)