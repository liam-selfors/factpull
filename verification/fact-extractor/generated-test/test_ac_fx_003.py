# hotdocs-criterion: sha256:89f205f45e3f042dd3f281bc01c49a9f824dc35087b88922cdc31521971fa788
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
    assert list(r.iterdir()) == []

    fp_path = _tool_fp_records_path()
    assert fp_path.is_file()
    fp_records = load_module(str(fp_path), "fp_records")

    chunk = fp_records.Chunk(source_id="s", index=0, start=0, end=3, text="Ada")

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

    assert len(calls) == 1
    facts = field(result, "facts")
    assert len(facts) == 1
    fact = facts[0]

    assert isinstance(fact, fp_records.Fact)
    assert Path(inspect.getfile(type(fact))).resolve() == fp_path.resolve()
    assert field(fact, "kind") == "entity"
    assert field(fact, "entity_type") == "person"
    assert field(fact, "entity_name") == "Ada"