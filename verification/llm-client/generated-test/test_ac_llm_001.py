# hotdocs-criterion: sha256:6a0bcff1ae95fc09c01ce24d3ff5721052fd52ef46477f82eca399d9e7edb93d
import subprocess

import llm_client


STDOUT = '{"type": "result", "is_error": false, "result": "", "structured_output": {"facts": []}}'


class _Result:
    def __init__(self, args):
        self.args = args
        self.returncode = 0
        self.stdout = STDOUT
        self.stderr = ""


def _make_stub(calls):
    def stub(*args, **kwargs):
        calls.append((args, dict(kwargs)))
        argv = args[0] if args else kwargs.get("args")
        return _Result(argv)

    return stub


def _argv_of(call_record):
    args, kwargs = call_record
    return list(args[0]) if args else list(kwargs["args"])


def test_call_runs_exact_command_and_returns_structured_output():
    calls = []
    stub = _make_stub(calls)
    environ = {"PATH": "/bin", "ANTHROPIC_API_KEY": "k", "FACTPULL_CLAUDE": "/opt/claude"}

    result = llm_client.call(
        "Be exact.",
        "Text here",
        {"type": "object", "required": ["facts"]},
        model="claude-sonnet-5-5",
        runner=stub,
        environ=environ,
        timeout=30,
    )

    assert result == {"facts": []}

    assert len(calls) == 1
    args, kwargs = calls[0]
    assert _argv_of(calls[0]) == [
        "/opt/claude",
        "-p",
        "--model",
        "claude-sonnet-5-5",
        "--tools",
        "",
        "--safe-mode",
        "--settings",
        '{"verbose":false}',
        "--output-format",
        "json",
        "--json-schema",
        '{"required":["facts"],"type":"object"}',
        "--system-prompt",
        "Be exact.",
    ]
    assert kwargs["input"] == "Text here"
    assert kwargs["capture_output"] is True
    assert kwargs["text"] is True
    assert kwargs["timeout"] == 30
    assert dict(kwargs["env"]) == {"PATH": "/bin", "FACTPULL_CLAUDE": "/opt/claude"}

    assert "ANTHROPIC_API_KEY" in environ
    assert environ["ANTHROPIC_API_KEY"] == "k"


def test_call_defaults_command_to_claude_with_empty_environ():
    calls = []
    stub = _make_stub(calls)
    environ = {}

    llm_client.call(
        "Be exact.",
        "Text here",
        {"type": "object", "required": ["facts"]},
        model="claude-sonnet-5-5",
        runner=stub,
        environ=environ,
        timeout=30,
    )

    assert len(calls) == 1
    argv = _argv_of(calls[0])
    assert argv[0] == "claude"