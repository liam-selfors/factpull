# hotdocs-criterion: sha256:8930719f2fe75584e777af7653b3caf5e5dda4f2b768b3e335bbb58b946287f3
import json
import os
import stat
import sys
import types

import cross_checker


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def test_ac_xchk_003_llm_client_loaded_from_tool_root(tmp_path, monkeypatch):
    r = tmp_path / "r"
    r.mkdir()
    assert not (r / "gen").exists()

    log_path = tmp_path / "script.log"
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

    script_path = tmp_path / "fake_claude"
    source = (
        "#!" + sys.executable + "\n"
        + "import sys\n"
        + "sys.stdin.read()\n"
        + "with open(" + repr(str(log_path)) + ", 'a') as f:\n"
        + "    f.write('ran\\n')\n"
        + "sys.stdout.write(" + repr(output) + ")\n"
        + "sys.exit(0)\n"
    )
    script_path.write_text(source)
    os.chmod(
        script_path,
        os.stat(script_path).st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH,
    )
    monkeypatch.setenv("FACTPULL_CLAUDE", str(script_path))

    claim = types.SimpleNamespace(
        claim_key="k1",
        kind="entity",
        entity_type="decision",
        entity_name="case material",
        subject=None,
        current_value="true",
    )
    table = {
        "source_id": "s",
        "entity": "t",
        "columns": ["item"],
        "rows": [["case material"]],
    }

    findings = cross_checker.find_cross_source(
        [claim], [table], [], model="m", repo_root=str(r)
    )

    assert log_path.is_file(), "the FACTPULL_CLAUDE script was not run"
    assert log_path.read_text().splitlines() == ["ran"]

    findings = list(findings)
    assert len(findings) == 1
    finding = findings[0]
    assert field(finding, "claim_key") == "k1"
    assert field(finding, "row") == 1
    assert field(finding, "column") == "item"