# hotdocs-criterion: sha256:43f1897b0a49b2b04433f859509a17fb6d1377fe211aa446bcf3840c9b5b64dc
import importlib.util
import inspect
import os
import subprocess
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


def _tool_root():
    gen = next(
        p for p in Path(fact_extractor.__file__).resolve().parents if p.name == "gen"
    )
    return gen.parent


def _tool_fp_records():
    base = _tool_root() / "gen" / "fp-records"
    path = base / "fp_records.py"
    if not path.is_file():
        path = base / "fp_records" / "__init__.py"
    path = path.resolve()
    existing = sys.modules.get("fp_records")
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file is not None and Path(existing_file).resolve() == path:
        return existing, path
    return load_module(str(path), "fp_records"), path


def test_ac_fx_003_falls_back_to_tool_root_fp_records(tmp_path):
    r = tmp_path / "r"
    r.mkdir()
    assert not (r / "gen").exists()

    fp_records, fp_path = _tool_fp_records()

    chunk = fp_records.Chunk(source_id="s", index=0, start=0, end=3, text="Ada")

    calls = []

    def stub(system, prompt, schema, *, model, cache_dir=None, timeout=300,
             runner=subprocess.run, environ=None):
        calls.append((system, prompt, model, cache_dir))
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

    assert len(calls) == 1

    facts = field(result, "facts")
    assert len(facts) == 1
    fact = facts[0]

    # The fact's class is the Fact class defined in the tool root's
    # gen/fp-records/fp_records.py.
    fact_cls = type(fact)
    assert fact_cls.__name__ == "Fact"
    assert Path(inspect.getfile(fact_cls)).resolve() == fp_path
    assert isinstance(fact, fp_records.Fact)

    assert field(fact, "entity_name") == "Ada"
    assert field(fact, "entity_type") == "person"