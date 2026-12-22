# hotdocs-criterion: sha256:2b2416b2827f0449ac7c85b5933b3fb108c61a95a5fad8497d9771b7d41c55d9
import hashlib
import importlib.util
import os
import sys
from pathlib import Path

import dmt_writer


T_NAME = "t" * 40
REL_NAME = "r" * 40
EXPECTED_FK = "fk_tttttttttttttttttttttttttttttttttttttttt_rrrrrrrrrr_7adf2d0c"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _tool_root():
    gen = next(p for p in Path(dmt_writer.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def _fp_records(repo_root):
    base = Path(repo_root) / "gen" / "fp-records"
    flat = base / "fp_records.py"
    path = flat if flat.is_file() else base / "fp_records" / "__init__.py"
    existing = sys.modules.get("fp_records")
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "fp_records")


def _build_model(fp_records):
    return fp_records.model_from_dict(
        {
            "entity_types": [
                {
                    "name": T_NAME,
                    "description": None,
                    "primary_key": ["id"],
                    "fields": [
                        {
                            "name": "id",
                            "type": "bigint",
                            "nullable": False,
                            "description": "",
                            "accepted_values": None,
                        }
                    ],
                    "source_ids": [],
                },
                {
                    "name": "u",
                    "description": None,
                    "primary_key": ["id"],
                    "fields": [
                        {
                            "name": "id",
                            "type": "bigint",
                            "nullable": False,
                            "description": "",
                            "accepted_values": None,
                        }
                    ],
                    "source_ids": [],
                },
            ],
            "relationships": [
                {
                    "name": REL_NAME,
                    "from_entity": T_NAME,
                    "from_fields": ["id"],
                    "to_entity": "u",
                    "to_fields": ["id"],
                    "nullable": False,
                }
            ],
        }
    )


def test_ac_dmtw_005_long_foreign_key_name_is_truncated_and_hashed():
    repo_root = str(_tool_root())
    fp_records = _fp_records(repo_root)
    model = _build_model(fp_records)

    doc = dmt_writer.model_document(model, "main", repo_root=repo_root)

    entities = field(doc, "entities")
    assert len(entities) == 2
    t_entity = entities[0]
    assert field(t_entity, "name") == T_NAME

    fks = field(t_entity, "foreign_keys")
    assert len(fks) == 1
    fk_name = field(fks[0], "name")

    full_name = "fk_" + T_NAME + "_" + REL_NAME
    digest = hashlib.sha256(full_name.encode("utf-8")).hexdigest()[:8]
    computed = full_name[:54] + "_" + digest

    assert fk_name == computed
    assert fk_name == EXPECTED_FK
    assert len(fk_name) == 63

    u_entity = entities[1]
    assert field(u_entity, "name") == "u"
    if isinstance(u_entity, dict):
        assert "foreign_keys" not in u_entity