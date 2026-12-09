# hotdocs-criterion: sha256:a3e1782524043fb639b017b7a41933fb77c90ba1586146f16c6487477722e1f4
import importlib.util
import os
import sys
from pathlib import Path

import fact_extractor


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def _tool_root_fp_records():
    gen = next(
        p for p in Path(fact_extractor.__file__).resolve().parents if p.name == "gen"
    )
    path = gen / "fp-records" / "fp_records.py"
    assert path.is_file(), "tool root fp_records.py not found at " + str(path)
    existing = sys.modules.get("fp_records")
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file is not None and Path(existing_file).resolve() == path.resolve():
        return existing
    return load_module(str(path), "fp_records")


def test_ac_fx_003_falls_back_to_tool_root_fp_records(tmp_path):
    r = tmp_path / "r"
    r.mkdir()
    assert os.listdir(r) == []
    assert not (r / "gen").exists()

    fp_records = _tool_root_fp_records()
    chunk = fp_records.Chunk(source_id="s", index=0, start=0, end=3, text="Ada")

    def stub(system, prompt, schema, *, model, cache_dir=None, timeout=300,
             runner=None, environ=None):
        return {
            "facts": [
                {
                    "kind": "entity",
                    "entity_type": "person",
                    "entity_name": "Ada",
                    "quote": "Ada",
                    "confidence": 1,
                }
            ]
        }

    result = fact_extractor.extract([chunk], model="m", call=stub, repo_root=str(r))

    facts = field(result, "facts")
    assert len(facts) == 1
    fact = facts[0]
    assert isinstance(fact, fp_records.Fact), (
        "fact class " + repr(type(fact)) + " from "
        + repr(getattr(sys.modules.get(type(fact).__module__), "__file__", None))
        + " is not the tool root's fp_records.Fact"
    )
    assert field(fact, "entity_name") == "Ada"