# hotdocs-criterion: sha256:2961d92efd3fdc0830d58f0e80f62f0790a04976e12e3a85d6231d28abddc496
import os
import stat
import sys
import time

import pytest

import dmt_runner


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def write_script(path, body):
    source = "#!" + sys.executable + "\n" + body
    path.write_text(source, encoding="utf-8")
    mode = os.stat(str(path)).st_mode
    os.chmod(str(path), mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


@pytest.mark.skipif(sys.platform.startswith("win"), reason="requires shebang scripts")
def test_run_dmt_captures_result_fields(tmp_path):
    script_dir = tmp_path / "bin"
    script_dir.mkdir()
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    cwd_log = tmp_path / "cwd.log"

    body = (
        "import os\n"
        "import sys\n"
        "with open(" + repr(str(cwd_log)) + ", 'w', encoding='utf-8') as f:\n"
        "    f.write(os.getcwd())\n"
        "sys.stdout.write(' '.join(sys.argv[1:]) + '\\n')\n"
        "sys.stdout.write(os.environ.get('X', '') + '\\n')\n"
        "sys.stdout.flush()\n"
        "sys.stderr.write('warn\\n')\n"
        "sys.stderr.flush()\n"
        "sys.exit(3)\n"
    )
    script = write_script(script_dir / "fake-dmt", body)

    result = dmt_runner.run_dmt(
        str(project_dir),
        ["plan", "--offline"],
        dmt_command=str(script),
        env={"X": "42"},
    )

    assert list(field(result, "args")) == ["plan", "--offline"]
    assert field(result, "exit_code") == 3
    assert field(result, "ok") is False
    assert field(result, "timed_out") is False
    stdout = field(result, "stdout")
    assert "plan --offline" in stdout
    assert "42" in stdout
    assert "warn" in field(result, "stderr")
    assert list(field(result, "diagnostics")) == []
    assert field(result, "tests") is None

    assert cwd_log.is_file()
    ran_in = cwd_log.read_text(encoding="utf-8")
    assert os.path.realpath(ran_in) == os.path.realpath(str(project_dir))


def test_run_dmt_missing_command_raises(tmp_path):
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    with pytest.raises(dmt_runner.DmtNotFound) as excinfo:
        dmt_runner.run_dmt(str(project_dir), ["plan"], dmt_command="/no/such/dmt")
    assert "/no/such/dmt" in str(excinfo.value)


@pytest.mark.skipif(sys.platform.startswith("win"), reason="requires shebang scripts")
def test_run_dmt_timeout(tmp_path):
    script_dir = tmp_path / "bin"
    script_dir.mkdir()
    project_dir = tmp_path / "project"
    project_dir.mkdir()

    body = (
        "import time\n"
        "time.sleep(10)\n"
    )
    script = write_script(script_dir / "slow-dmt", body)

    start = time.monotonic()
    result = dmt_runner.run_dmt(
        str(project_dir),
        ["plan"],
        dmt_command=str(script),
        timeout=0.5,
    )
    elapsed = time.monotonic() - start

    assert elapsed < 5
    assert field(result, "exit_code") == -1
    assert field(result, "timed_out") is True