# hotdocs-criterion: sha256:698b1955410ec88d673da79d63d391a2adc1ae38c43c88b35db1bdd35e7af404
import json
import subprocess

import pytest

import llm_client


SCHEMA = {"type": "object"}


def make_runner(stdout, log):
    def runner(argv, **kwargs):
        log.append(list(argv))
        return subprocess.CompletedProcess(args=argv, returncode=0, stdout=stdout, stderr="")
    return runner


def failing_runner(argv, **kwargs):
    pytest.fail("runner must not be run for a cached reply")


def cache_path(d, key):
    return d / key[:2] / (key + ".json")


def test_usage_recorded_beside_reply_and_totals(tmp_path):
    d = tmp_path / "cache"
    d.mkdir()
    stdout = (
        '{"type": "result", "is_error": false, "result": "", "structured_output": {"facts": []},'
        ' "usage": {"input_tokens": 3, "cache_creation_input_tokens": 2577, "cache_read_input_tokens": 1936,'
        ' "output_tokens": 710, "service_tier": "standard"}}'
    )
    log = []
    stub = make_runner(stdout, log)
    llm_client.reset_usage()

    first = llm_client.call("s", "p", SCHEMA, model="m", cache_dir=str(d), runner=stub)
    second = llm_client.call("s", "p", SCHEMA, model="m", cache_dir=str(d), runner=stub)

    assert first == {"facts": []}
    assert second == {"facts": []}
    assert len(log) == 1

    k = llm_client.cache_key("m", "s", "p", SCHEMA)
    path = cache_path(d, k)
    assert path.is_file()
    assert path.read_text(encoding="utf-8") == (
        '{"model": "m", "response": {"facts": []}, "usage": {"cache_read": 1936, '
        '"cache_write": 2577, "output": 710, "uncached": 3}}'
    )

    assert llm_client.usage_totals() == {
        "calls": 1,
        "cached": 1,
        "unrecorded": 0,
        "uncached": 3,
        "cache_write": 2577,
        "cache_read": 1936,
        "output": 710,
    }


def test_cache_file_without_usage_is_read_as_before(tmp_path):
    d = tmp_path / "cache"
    d.mkdir()
    llm_client.reset_usage()
    k = llm_client.cache_key("m", "s", "q", SCHEMA)
    path = cache_path(d, k)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('{"model": "m", "response": {"facts": [1]}}', encoding="utf-8")

    result = llm_client.call("s", "q", SCHEMA, model="m", cache_dir=str(d), runner=failing_runner)

    assert result == {"facts": [1]}
    assert llm_client.usage_totals() == {
        "calls": 0,
        "cached": 1,
        "unrecorded": 0,
        "uncached": 0,
        "cache_write": 0,
        "cache_read": 0,
        "output": 0,
    }


def test_unrecorded_and_failed_calls_counted():
    llm_client.reset_usage()
    log1 = []
    log2 = []
    first = make_runner(
        '{"type": "result", "is_error": false, "result": "", "structured_output": {"facts": []}}',
        log1,
    )
    second = make_runner(
        '{"type": "result", "is_error": false, "result": "", "usage": {"input_tokens": 5, "output_tokens": "x"}}',
        log2,
    )

    result = llm_client.call("s", "r", SCHEMA, model="m", runner=first)
    assert result == {"facts": []}

    with pytest.raises(llm_client.LlmError) as excinfo:
        llm_client.call("s", "t", SCHEMA, model="m", runner=second)
    err = excinfo.value
    category = err["category"] if isinstance(err, dict) else getattr(err, "category")
    assert category == "bad_output"

    assert len(log1) == 1
    assert len(log2) == 1
    assert llm_client.usage_totals() == {
        "calls": 2,
        "cached": 0,
        "unrecorded": 1,
        "uncached": 5,
        "cache_write": 0,
        "cache_read": 0,
        "output": 0,
    }