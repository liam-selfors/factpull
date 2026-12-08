# hotdocs-criterion: sha256:2189c62038338f79a160169e13c334cd20e17584b0dfb7032b2f4e9f9d3f588d
import os
import stat
import sys

import dmt_runner


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def write_fake_dmt(path, log_path, fail_on_apply):
    source = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'test':\n"
        "    print(" + repr("Tests: 2 passed, 0 failed, 0 errored") + ")\n"
        "sys.stdout.flush()\n"
        "if " + repr(bool(fail_on_apply)) + " and arg == 'apply':\n"
        "    sys.exit(1)\n"
        "sys.exit(0)\n"
    )
    path.write_text(source, encoding="utf-8")
    mode = os.stat(path).st_mode
    os.chmod(path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def read_log(log_path):
    if not log_path.exists():
        return []
    return [line for line in log_path.read_text(encoding="utf-8").splitlines() if line != ""]


def test_build_stops_after_failing_apply(tmp_path):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    tools = tmp_path / "tools"
    tools.mkdir()
    log_path = tmp_path / "calls.log"
    script = tools / "fake_dmt"
    write_fake_dmt(script, log_path, fail_on_apply=True)

    results = dmt_runner.build(str(project_dir), dmt_command=str(script))

    assert len(results) == 3
    assert [list(field(r, "args")) for r in results] == [["compile"], ["plan"], ["apply"]]
    assert field(results[0], "ok") is True
    assert field(results[1], "ok") is True
    assert field(results[2], "ok") is False
    assert read_log(log_path) == ["compile", "plan", "apply"]


def test_build_runs_all_four_when_all_succeed(tmp_path):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    tools = tmp_path / "tools"
    tools.mkdir()
    log_path = tmp_path / "calls.log"
    script = tools / "fake_dmt"
    write_fake_dmt(script, log_path, fail_on_apply=False)

    results = dmt_runner.build(str(project_dir), dmt_command=str(script))

    assert len(results) == 4
    assert [list(field(r, "args")) for r in results] == [
        ["compile"], ["plan"], ["apply"], ["test"]
    ]
    assert all(field(r, "ok") is True for r in results)
    fourth = results[3]
    assert list(field(fourth, "args")) == ["test"]
    tests = field(fourth, "tests")
    assert tests is not None
    assert field(tests, "passed") == 2
    assert read_log(log_path) == ["compile", "plan", "apply", "test"]