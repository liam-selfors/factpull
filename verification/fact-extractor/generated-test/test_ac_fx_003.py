# hotdocs-criterion: sha256:561a1ceecf0d20259258c1e5f9d77da6794612423629cda887fe88e8f31a74af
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


def _tool_root():
    here = Path(fact_extractor.__file__).resolve()
    gen = next(p for p in here.parents if p.name == "gen")
    return gen.parent


def _fp_records_path(tool_root):
    base = tool_root / "gen" / "fp-records"
    flat = base / "fp_records.py"
    if flat.is_file():
        return flat
    return base / "fp_records" / "__init__.py"


def test_ac_fx_003_falls_back_to_tool_root_fp_records(tmp_path):
    r = tmp_path / "r"
    r.mkdir()
    assert not (r / "gen").exists()
    assert list(r.iterdir()) == []

    tool_root = _tool_root()
    fp_path = _fp_records_path(tool_root)
    assert fp_path.is_file()

    sentinel = object()
    previous = sys.modules.get("fp_records", sentinel)
    try:
        fp_records = load_module(str(fp_path), "fp_records")

        chunk = fp_records.Chunk(source_id="s", index=0, start=0, end=3, text="Ada")

        reply = {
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

        def stub(system, prompt, schema, *, model, cache_dir=None, timeout=300,
                 runner=None, environ=None):
            return {
                "facts": [dict(item) for item in reply["facts"]]
            }

        result = fact_extractor.extract([chunk], model="m", call=stub, repo_root=str(r))

        facts = field(result, "facts")
        assert len(facts) == 1
        fact = facts[0]
        assert isinstance(fact, fp_records.Fact), (
            "fact is " + repr(type(fact)) + ", expected Fact from " + repr(str(fp_path))
        )
        assert field(fact, "entity_name") == "Ada"
    finally:
        if previous is sentinel:
            sys.modules.pop("fp_records", None)
        else:
            sys.modules["fp_records"] = previous