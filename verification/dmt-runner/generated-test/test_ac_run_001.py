# hotdocs-criterion: sha256:c161cdc9ab9b7c1faade532d044585eed78fbf616c830e40841a5d3f8aa094d4
import os
import stat
import sys
import time
from pathlib import Path

import pytest

import dmt_runner


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def write_script(path, body):
    source = "#!" + sys.executable + "\n" + body
    path.write_text(source, encoding="utf-8")
    mode = os.stat(path).st_mode
    os.chmod(path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


def test_run_dmt_captures_result_fields_and_cwd(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    project_dir = tmp_path / "project"
    project_dir.mkdir()
    cwd_log = tmp_path / "cwd.log"

    body = (
        "import os\n"
        "import sys\n"
        "with open(" + repr(str(cwd_log)) + ", 'a', encoding='utf-8') as fh:\n"
        "    fh.write(os.getcwd() + '\\n')\n"
        "sys.stdout.write(' '.join(sys.argv[1:]) + '\\n')\n"
        "sys.stdout.write(os.environ.get('X', '') + '\\n')\n"
        "sys.stdout.flush()\n"
        "sys.stderr.write('warn\\n')\n"
        "sys.stderr.flush()\n"
        "sys.exit(3)\n"
    )
    script = write_script(bin_dir / "fake-dmt", body)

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
    stderr = field(result, "stderr")
    assert "plan --offline" in stdout
    assert "42" in stdout
    assert "warn" in stderr
    assert list(field(result, "diagnostics")) == []
    assert field(result, "tests") is None

    assert cwd_log.is_file()
    lines = [ln for ln in cwd_log.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(lines) == 1
    assert Path(lines[0]).resolve() == project_dir.resolve()


def test_run_dmt_missing_command_raises_dmt_not_found(tmp_path):
    project_dir = tmp_path / "project"
    project_dir.mkdir()

    with pytest.raises(dmt_runner.DmtNotFound) as excinfo:
        dmt_runner.run_dmt(
            str(project_dir),
            ["compile"],
            dmt_command="/no/such/dmt",
        )
    assert "/no/such/dmt" in str(excinfo.value)


def test_run_dmt_timeout_kills_and_reports(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    project_dir = tmp_path / "project"
    project_dir.mkdir()

    body = (
        "import time\n"
        "time.sleep(10)\n"
    )
    script = write_script(bin_dir / "slow-dmt", body)

    start = time.monotonic()
    result = dmt_runner.run_dmt(
        str(project_dir),
        ["test"],
        dmt_command=str(script),
        timeout=0.5,
    )
    elapsed = time.monotonic() - start

    assert elapsed < 5
    assert field(result, "exit_code") == -1
    assert field(result, "timed_out") is True