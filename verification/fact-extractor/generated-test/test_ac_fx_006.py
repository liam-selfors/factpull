# hotdocs-criterion: sha256:2db6493612a572fb57658ed1b11f05a7f5b7837ba7237f972b36bda86fce62f9
import importlib.util
import json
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


def _gen_dir():
    return next(p for p in Path(fact_extractor.__file__).resolve().parents if p.name == "gen")


def _dep(slug):
    module_name = slug.replace("-", "_")
    base = _gen_dir() / slug
    flat = base / (module_name + ".py")
    path = flat if flat.is_file() else base / module_name / "__init__.py"
    existing = sys.modules.get(module_name)
    if existing is not None:
        existing_file = getattr(existing, "__file__", None)
        if existing_file and Path(existing_file).resolve() == path.resolve():
            return existing
    return load_module(str(path), module_name)


def _stubbed_call(llm_client, runs):
    def runner(argv, input=None, capture_output=False, text=False, timeout=None, env=None, **kwargs):
        runs.append(input)
        stdout = json.dumps({
            "type": "result",
            "subtype": "success",
            "is_error": False,
            "result": "",
            "structured_output": {"facts": []},
        })
        return subprocess.CompletedProcess(argv, 0, stdout=stdout, stderr="")

    def call(system, prompt, schema, *, model, cache_dir=None):
        return llm_client.call(system, prompt, schema, model=model, cache_dir=cache_dir,
                               runner=runner, environ={})

    return call


def test_ac_fx_006_is_cached_reflects_reply_files(tmp_path):
    repo_root = str(_gen_dir().parent)
    fp_records = _dep("fp-records")
    llm_client = _dep("llm-client")

    text1 = "Ada owns the plan."
    text2 = "  \n"
    c1 = fp_records.chunk_from_dict({"source_id": "s", "index": 0, "start": 0, "end": len(text1),
                                     "text": text1, "page": None})
    c2 = fp_records.chunk_from_dict({"source_id": "s", "index": 1, "start": len(text1),
                                     "end": len(text1) + len(text2), "text": text2, "page": None})

    d = tmp_path / "cache"
    d.mkdir()
    cache_dir = str(d)

    assert fact_extractor.is_cached([c1, c2], model="m", cache_dir=cache_dir, repo_root=repo_root) is False

    runs = []
    call = _stubbed_call(llm_client, runs)
    fact_extractor.extract([c1, c2], model="m", call=call, cache_dir=cache_dir, repo_root=repo_root)
    assert len(runs) >= 1

    assert fact_extractor.is_cached([c1, c2], model="m", cache_dir=cache_dir, repo_root=repo_root) is True
    assert fact_extractor.is_cached([c1], model="other", cache_dir=cache_dir, repo_root=repo_root) is False
    assert fact_extractor.is_cached([], model="m", cache_dir=cache_dir, repo_root=repo_root) is True
    assert fact_extractor.is_cached([c2], model="m", cache_dir=cache_dir, repo_root=repo_root) is True