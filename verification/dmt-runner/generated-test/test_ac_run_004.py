# hotdocs-criterion: sha256:dcf10a06a0d8aa13ea891a723308112189068819025ac9241d34fe75ce46a48d
import os
import stat
import sys

import dmt_runner


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def write_fake_dmt(path, log_path, fail_apply):
    source = (
        "#!" + sys.executable + "\n"
        "import sys\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(" + repr(str(log_path)) + ", 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'test':\n"
        "    print(" + repr("Tests: 2 passed, 0 failed, 0 errored") + ")\n"
        "if " + repr(bool(fail_apply)) + " and arg == 'apply':\n"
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
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    log_path = tmp_path / "calls.log"
    script = tmp_path / "fake_dmt_fail.py"
    write_fake_dmt(script, log_path, fail_apply=True)

    results = dmt_runner.build(str(project_dir), dmt_command=str(script))

    assert len(results) == 3
    assert [list(field(r, "args")) for r in results] == [["compile"], ["plan"], ["apply"]]
    assert field(results[0], "ok") is True
    assert field(results[1], "ok") is True
    assert field(results[2], "ok") is False
    assert read_log(log_path) == ["compile", "plan", "apply"]


def test_build_runs_all_four_when_all_succeed(tmp_path):
    project_dir = tmp_path / "proj"
    project_dir.mkdir()
    log_path = tmp_path / "calls.log"
    script = tmp_path / "fake_dmt_ok.py"
    write_fake_dmt(script, log_path, fail_apply=False)

    results = dmt_runner.build(str(project_dir), dmt_command=str(script))

    assert len(results) == 4
    assert [list(field(r, "args")) for r in results] == [
        ["compile"], ["plan"], ["apply"], ["test"]
    ]
    for r in results:
        assert field(r, "ok") is True
    tests = field(results[3], "tests")
    assert tests is not None
    assert field(tests, "passed") == 2
    assert read_log(log_path) == ["compile", "plan", "apply", "test"]