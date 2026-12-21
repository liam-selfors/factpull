# hotdocs-criterion: sha256:0859faf518495152aa7e4fba3f3fe35e4fb39988cb9f09749145195d69083f36
import importlib.util
import os
import sys
from pathlib import Path

import dmt_writer


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tool_root():
    gen = next(p for p in Path(dmt_writer.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def _load_fp_records(repo_root):
    base = Path(repo_root) / "gen" / "fp-records"
    flat = base / "fp_records.py"
    path = flat if flat.is_file() else base / "fp_records" / "__init__.py"
    existing = sys.modules.get("fp_records")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "fp_records")


def _build_model(fp_records):
    d = {
        "entity_types": [
            {
                "name": "customers",
                "description": "Rows of c.csv.",
                "primary_key": ["customer_id"],
                "fields": [
                    {
                        "name": "customer_id",
                        "type": "integer",
                        "nullable": False,
                        "description": 'From column "id".',
                        "accepted_values": None,
                    },
                    {
                        "name": "segment",
                        "type": "string(16)",
                        "nullable": True,
                        "description": None,
                        "accepted_values": ["a", "b"],
                    },
                ],
            },
            {
                "name": "orders",
                "description": None,
                "primary_key": ["order_id"],
                "fields": [
                    {
                        "name": "order_id",
                        "type": "integer",
                        "nullable": False,
                        "description": None,
                        "accepted_values": None,
                    },
                    {
                        "name": "customer_id",
                        "type": "integer",
                        "nullable": True,
                        "description": None,
                        "accepted_values": None,
                    },
                ],
            },
        ],
        "relationships": [
            {
                "name": "orders_customer_id",
                "from_entity": "orders",
                "from_fields": ["customer_id"],
                "to_entity": "customers",
                "to_fields": ["customer_id"],
            }
        ],
    }
    return fp_records.model_from_dict(d)


EXPECTED = {
    "version": 1,
    "entities": [
        {
            "name": "customers",
            "schema": "main",
            "description": "Rows of c.csv.",
            "columns": [
                {"name": "customer_id", "type": "integer", "nullable": False,
                 "description": 'From column "id".'},
                {"name": "segment", "type": "string(16)", "nullable": True,
                 "description": "", "accepted_values": ["a", "b"]},
            ],
            "primary_key": ["customer_id"],
        },
        {
            "name": "orders",
            "schema": "main",
            "description": "",
            "columns": [
                {"name": "order_id", "type": "integer", "nullable": False, "description": ""},
                {"name": "customer_id", "type": "integer", "nullable": True, "description": ""},
            ],
            "primary_key": ["order_id"],
            "foreign_keys": [
                {
                    "name": "fk_orders_orders_customer_id",
                    "columns": ["customer_id"],
                    "references": "ref('customers')",
                    "referenced_columns": ["customer_id"],
                }
            ],
        },
    ],
}


def test_model_document_matches_described_dict():
    repo_root = str(_tool_root())
    fp_records = _load_fp_records(repo_root)
    model = _build_model(fp_records)

    d = dmt_writer.model_document(model, "main", repo_root=repo_root)

    assert d == EXPECTED
    assert list(d["entities"][0]["columns"][1].keys()) == [
        "name", "type", "nullable", "description", "accepted_values",
    ]