# hotdocs-criterion: sha256:8f325a09795af9e63d8eff6d30deb0bb31079099eceabe2ff582ef56bc01b3a2
import json
import os
import stat
import sys
import types

import cross_checker


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_llm_client_falls_back_to_tool_root_when_repo_root_has_no_gen(tmp_path, monkeypatch):
    r = tmp_path / "r"
    r.mkdir()
    assert not (r / "gen").exists()
    assert list(r.iterdir()) == []

    log_path = tmp_path / "calls.log"
    output = json.dumps(
        {
            "type": "result",
            "is_error": False,
            "structured_output": {
                "checks": [
                    {"n": 1, "verdict": "disagrees", "column": "item", "confidence": 0.9}
                ]
            },
        }
    )

    script_dir = tmp_path / "bin"
    script_dir.mkdir()
    script_path = script_dir / "fake_claude.py"
    source = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "sys.stdin.read()\n"
        "with open(" + repr(str(log_path)) + ", 'a') as f:\n"
        "    f.write('call\\n')\n"
        "sys.stdout.write(" + repr(output) + ")\n"
        "sys.stdout.flush()\n"
        "sys.exit(0)\n"
    )
    script_path.write_text(source)
    script_path.chmod(script_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    monkeypatch.setenv("FACTPULL_CLAUDE", str(script_path))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)

    claim = types.SimpleNamespace(
        claim_key="k1",
        kind="entity",
        entity_type="decision",
        entity_name="case material",
        subject=None,
        current_value="true",
    )
    table = {"source_id": "s", "entity": "t", "columns": ["item"], "rows": [["case material"]]}

    findings = cross_checker.find_cross_source([claim], [table], [], model="m", repo_root=str(r))

    assert log_path.is_file(), "the FACTPULL_CLAUDE script was not run"
    assert log_path.read_text().splitlines() == ["call"]

    findings = list(findings)
    assert len(findings) == 1
    finding = findings[0]
    assert field(finding, "claim_key") == "k1"
    assert field(finding, "row") == 1
    assert field(finding, "column") == "item"
    assert field(finding, "source_id") == "s"
    assert field(finding, "entity") == "t"
    assert field(finding, "value") == "case material"