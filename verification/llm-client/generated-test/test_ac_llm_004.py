# hotdocs-criterion: sha256:aff0cd8794f9961d87f445f1325fa42717eb572c059d9dd86c86b1b22025060b
import subprocess
from types import SimpleNamespace

import pytest

import llm_client


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def make_stub(returncode, stdout, stderr=""):
    calls = []

    def stub(argv, **kwargs):
        calls.append((list(argv), dict(kwargs)))
        return subprocess.CompletedProcess(argv, returncode, stdout=stdout, stderr=stderr)

    stub.calls = calls
    return stub


VERBOSE_STDOUT = (
    '[{"type": "system"}, {"type": "assistant"}, '
    '{"type": "result", "is_error": false, "structured_output": {"color": "Red"}}, '
    '{"type": "rate_limit_event"}]'
)


def test_verbose_array_returns_structured_output_of_result_element():
    stub = make_stub(0, VERBOSE_STDOUT, "")
    result = llm_client.call("s", "p", {"type": "object"}, model="m", runner=stub, environ={})
    assert result == {"color": "Red"}
    assert len(stub.calls) == 1


def test_array_without_result_element_raises_bad_output():
    stub = make_stub(0, '[{"type": "system"}]', "")
    with pytest.raises(llm_client.LlmError) as excinfo:
        llm_client.call("s", "p", {"type": "object"}, model="m", runner=stub, environ={})
    assert field(excinfo.value, "category") == "bad_output"