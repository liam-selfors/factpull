# hotdocs-criterion: sha256:65f31380e3c90d61a011769c9888d6d6ce8ff62160502ce129517dde0f3b7e36
import importlib.util
import sys
from pathlib import Path

import dmt_writer


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _tool_root():
    gen = next(p for p in Path(dmt_writer.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def _load_fp_records(root):
    base = Path(root) / "gen" / "fp-records"
    flat = base / "fp_records.py"
    path = flat if flat.is_file() else base / "fp_records" / "__init__.py"
    existing = sys.modules.get("fp_records")
    if existing is not None and getattr(existing, "__file__", None):
        if Path(existing.__file__).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fp_records")


def _build_model(fp_records):
    return fp_records.model_from_dict(
        {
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
                            "description": "",
                            "accepted_values": ["a", "b"],
                        },
                    ],
                    "source_ids": [],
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
                            "description": "",
                            "accepted_values": None,
                        },
                        {
                            "name": "customer_id",
                            "type": "integer",
                            "nullable": True,
                            "description": "",
                            "accepted_values": None,
                        },
                    ],
                    "source_ids": [],
                },
            ],
            "relationships": [
                {
                    "name": "orders_customer_id",
                    "from_entity": "orders",
                    "from_fields": ["customer_id"],
                    "to_entity": "customers",
                    "to_fields": ["customer_id"],
                    "nullable": True,
                }
            ],
        }
    )


def test_ac_dmtw_001_model_document():
    root = _tool_root()
    fp_records = _load_fp_records(root)
    model = _build_model(fp_records)

    d = dmt_writer.model_document(model, "main", repo_root=str(root))

    expected = {
        "version": 1,
        "entities": [
            {
                "name": "customers",
                "schema": "main",
                "description": "Rows of c.csv.",
                "columns": [
                    {
                        "name": "customer_id",
                        "type": "integer",
                        "nullable": False,
                        "description": 'From column "id".',
                    },
                    {
                        "name": "segment",
                        "type": "string(16)",
                        "nullable": True,
                        "description": "",
                        "accepted_values": ["a", "b"],
                    },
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

    assert d == expected
    assert list(d["entities"][0]["columns"][1].keys()) == [
        "name",
        "type",
        "nullable",
        "description",
        "accepted_values",
    ]