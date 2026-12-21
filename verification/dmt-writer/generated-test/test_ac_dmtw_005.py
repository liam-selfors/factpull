# hotdocs-criterion: sha256:674f25a0b973ea4b5ed302915161a65511553e57ee53ecfbd694bf5685724a4d
import hashlib
import importlib.util
import os
import sys
from pathlib import Path

import dmt_writer


T_NAME = "t" * 40
U_NAME = "u"
R_NAME = "r" * 40
EXPECTED_FK_NAME = "fk_tttttttttttttttttttttttttttttttttttttttt_rrrrrrrrrr_7adf2d0c"


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(p for p in Path(dmt_writer.__file__).resolve().parents if p.name == "gen")


def _load_fp_records():
    gen = _gen_dir()
    base = gen / "fp-records"
    flat = base / "fp_records.py"
    path = flat if flat.is_file() else base / "fp_records" / "__init__.py"
    existing = sys.modules.get("fp_records")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and os.path.realpath(existing_file) == os.path.realpath(str(path)):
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
                    "name": U_NAME,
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
                    "name": R_NAME,
                    "from_entity": T_NAME,
                    "from_fields": ["id"],
                    "to_entity": U_NAME,
                    "to_fields": ["id"],
                    "nullable": False,
                }
            ],
        }
    )


def test_ac_dmtw_005_long_foreign_key_name_is_truncated_with_hash():
    fp_records = _load_fp_records()
    model = _build_model(fp_records)
    tool_root = str(_gen_dir().parent)

    doc = dmt_writer.model_document(model, "main", repo_root=tool_root)

    entities = field(doc, "entities")
    by_name = {field(e, "name"): e for e in entities}
    assert T_NAME in by_name

    t_entity = by_name[T_NAME]
    fks = field(t_entity, "foreign_keys")
    assert len(fks) == 1
    fk_name = field(fks[0], "name")

    full_name = "fk_" + T_NAME + "_" + R_NAME
    computed = full_name[:54] + "_" + hashlib.sha256(full_name.encode("utf-8")).hexdigest()[:8]

    assert fk_name == EXPECTED_FK_NAME
    assert len(fk_name) == 63
    assert fk_name == computed