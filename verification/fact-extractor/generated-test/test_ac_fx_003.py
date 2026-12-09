# hotdocs-criterion: sha256:a1389db36d1300a03548f9e0e80ce5e5bb658f512f5747841ac99f65d5a8c65a
import importlib.util
import inspect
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


def _tool_fp_records_path():
    base = _tool_root() / "gen" / "fp-records"
    flat = base / "fp_records.py"
    if flat.is_file():
        return flat
    return base / "fp_records" / "__init__.py"


def test_ac_fx_003_falls_back_to_tool_root_fp_records(tmp_path):
    r = tmp_path / "repo"
    r.mkdir()
    assert not (r / "gen").exists()

    fp_path = _tool_fp_records_path()
    assert fp_path.is_file()
    fp = load_module(str(fp_path), "fp_records")

    chunk = fp.Chunk(source_id="s", index=0, start=0, end=3, text="Ada")

    calls = []

    def stub(system, prompt, schema, *, model, cache_dir=None, timeout=300,
             runner=None, environ=None):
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

    facts = field(result, "facts")
    assert len(facts) == 1
    fact = facts[0]

    fact_cls = type(fact)
    assert fact_cls.__name__ == "Fact"
    assert Path(inspect.getfile(fact_cls)).resolve() == fp_path.resolve()
    assert isinstance(fact, fp.Fact)

    assert field(fact, "entity_name") == "Ada"
    assert len(calls) == 1