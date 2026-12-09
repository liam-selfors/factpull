# hotdocs-criterion: sha256:7a14e213d56d3ea1deb59f8ab7bd8c83aa4fbf8184eab2fbf6f5b8bc5d5c57ce
import importlib.util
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


def _tool_root_fp_records_path():
    gen = next(p for p in Path(fact_extractor.__file__).resolve().parents if p.name == "gen")
    base = gen / "fp-records"
    flat = base / "fp_records.py"
    if flat.is_file():
        return flat.resolve()
    return (base / "fp_records" / "__init__.py").resolve()


def _get_tool_fp_records():
    path = _tool_root_fp_records_path()
    existing = sys.modules.get("fp_records")
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path:
            return existing, path
    return load_module(str(path), "fp_records"), path


def test_ac_fx_003_falls_back_to_tool_root_fp_records(tmp_path):
    r = tmp_path / "r"
    r.mkdir()
    assert not (r / "gen").exists()

    fp_records, fp_path = _get_tool_fp_records()

    chunk = fp_records.Chunk(source_id="s", index=0, start=0, end=3, text="Ada")

    calls = []

    def stub(system, prompt, schema, *, model, cache_dir=None, timeout=300, runner=None, environ=None):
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

    # The Fact class must be the one from the tool root's gen/fp-records/fp_records.py.
    fact_cls_file = sys.modules[type(fact).__module__].__file__ if type(fact).__module__ in sys.modules else None
    assert isinstance(fact, fp_records.Fact), (
        "fact is "
        + repr(type(fact))
        + " from "
        + repr(fact_cls_file)
        + ", expected Fact from "
        + repr(str(fp_path))
    )
    assert type(fact) is fp_records.Fact

    assert field(fact, "kind") == "entity"
    assert field(fact, "entity_type") == "person"
    assert field(fact, "entity_name") == "Ada"