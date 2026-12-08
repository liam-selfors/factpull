# hotdocs-criterion: sha256:b28904b467bd78891e2cbb0d119ecf675c297a6c0eb40e2c951e36561914cc42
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


def _gen_dir():
    for p in Path(dmt_writer.__file__).resolve().parents:
        if p.name == "gen":
            return p
    return Path(os.getcwd()).resolve() / "gen"


def _load_fp_records(gen):
    base = gen / "fp-records"
    flat = base / "fp_records.py"
    path = flat if flat.is_file() else base / "fp_records" / "__init__.py"
    existing = sys.modules.get("fp_records")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), "fp_records")


def test_model_document_matches_described_shape():
    gen = _gen_dir()
    repo_root = str(gen.parent)
    fp_records = _load_fp_records(gen)

    model = fp_records.model_from_dict(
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
                            "description": None,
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

    d = dmt_writer.model_document(model, "main", repo_root=repo_root)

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
                    {
                        "name": "order_id",
                        "type": "integer",
                        "nullable": False,
                        "description": "",
                    },
                    {
                        "name": "customer_id",
                        "type": "integer",
                        "nullable": True,
                        "description": "",
                    },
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