# hotdocs-criterion: sha256:88b537efeed7fbfc2dc89f28f75b9bba56ea71878e16cd07803effaba6ceaaa1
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


def _tool_root():
    gen = next(p for p in Path(dmt_writer.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def _fp_records_path(root):
    base = root / "gen" / "fp-records"
    flat = base / "fp_records.py"
    if flat.is_file():
        return flat
    return base / "fp_records" / "__init__.py"


def _load_fp_records(root):
    path = _fp_records_path(root).resolve()
    existing = sys.modules.get("fp_records")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path:
            return existing
    return load_module(str(path), "fp_records")


def test_model_document_matches_described_shape():
    root = _tool_root()
    fp = _load_fp_records(root)

    customers = fp.EntityType(
        name="customers",
        description="Rows of c.csv.",
        primary_key=["customer_id"],
        fields=[
            fp.Field(
                name="customer_id",
                type="integer",
                nullable=False,
                description='From column "id".',
            ),
            fp.Field(
                name="segment",
                type="string(16)",
                nullable=True,
                accepted_values=["a", "b"],
            ),
        ],
    )
    orders = fp.EntityType(
        name="orders",
        description=None,
        primary_key=["order_id"],
        fields=[
            fp.Field(name="order_id", type="integer", nullable=False),
            fp.Field(name="customer_id", type="integer", nullable=True),
        ],
    )
    rel = fp.Relationship(
        name="orders_customer_id",
        from_entity="orders",
        from_fields=["customer_id"],
        to_entity="customers",
        to_fields=["customer_id"],
    )
    model = fp.LogicalModel(entity_types=[customers, orders], relationships=[rel])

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