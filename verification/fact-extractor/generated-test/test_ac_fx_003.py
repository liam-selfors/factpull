# hotdocs-criterion: sha256:98ee9a8a8a1957b0696b648b5df6a983deaefb0aa676cce3743b2219ae4dd374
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


def _tool_root():
    gen = next(
        p for p in Path(fact_extractor.__file__).resolve().parents if p.name == "gen"
    )
    return gen.parent


def _tool_fp_records():
    base = _tool_root() / "gen" / "fp-records"
    flat = base / "fp_records.py"
    path = flat if flat.is_file() else base / "fp_records" / "__init__.py"
    path = path.resolve()
    existing = sys.modules.get("fp_records")
    existing_file = getattr(existing, "__file__", None) if existing is not None else None
    if existing_file is not None and Path(existing_file).resolve() == path:
        return existing
    return load_module(str(path), "fp_records")


def test_ac_fx_003_falls_back_to_tool_root_fp_records(tmp_path):
    r = tmp_path / "r"
    r.mkdir()
    assert not (r / "gen").exists()

    fp_records = _tool_fp_records()
    chunk = fp_records.Chunk(source_id="s", index=0, start=0, end=3, text="Ada")

    calls = []

    def stub(system, prompt, schema, *, model, cache_dir=None, timeout=300,
             runner=None, environ=None):
        calls.append((system, prompt, schema, model, cache_dir))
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

    old_cwd = os.getcwd()
    try:
        os.chdir(str(tmp_path))
        result = fact_extractor.extract([chunk], model="m", call=stub, repo_root=str(r))
    finally:
        os.chdir(old_cwd)

    assert len(calls) == 1

    facts = field(result, "facts")
    assert len(facts) == 1
    fact = facts[0]

    expected_cls = fp_records.Fact
    assert isinstance(fact, expected_cls), (
        "fact is "
        + repr(type(fact))
        + " from "
        + repr(getattr(sys.modules.get(type(fact).__module__), "__file__", None))
        + ", expected Fact from "
        + repr(getattr(fp_records, "__file__", None))
    )
    assert field(fact, "kind") == "entity"
    assert field(fact, "entity_type") == "person"
    assert field(fact, "entity_name") == "Ada"