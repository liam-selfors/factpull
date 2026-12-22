# hotdocs-criterion: sha256:b340038d9b4b48413c0ef4b0bd0b381eb86fd23677644886dfeeab822cc2e6a0
import json
import os
import socket
import stat
import sys

import pytest

import build_task


def _free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]
    finally:
        s.close()


def _setup(tmp_path, monkeypatch):
    port = _free_port()
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    (w / "sources" / "t.csv").write_text("id\n1\n", encoding="utf-8")
    url = "postgresql://factpull@127.0.0.1:" + str(port) + "/factpull"
    duckdb_path = str(tmp_path / "factpull.duckdb")
    toml = (
        "[model]\n"
        + "provider = " + json.dumps("none") + "\n"
        + "\n"
        + "[output]\n"
        + "target = " + json.dumps("postgres") + "\n"
        + "postgres_url = " + json.dumps(url) + "\n"
        + "duckdb_path = " + json.dumps(duckdb_path) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    log_path = str(tmp_path / "dmt.log")
    plan_path = str(tmp_path / "plan.json")
    template_path = str(tmp_path / "template.duckdb")
    script = (
        "#!" + sys.executable + "\n"
        + "import os\n"
        + "import shutil\n"
        + "import sys\n"
        + "LOG = " + repr(log_path) + "\n"
        + "PLAN = " + repr(plan_path) + "\n"
        + "TEMPLATE = " + repr(template_path) + "\n"
        + "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        + "with open(LOG, 'a', encoding='utf-8') as f:\n"
        + "    f.write(arg + '\\n')\n"
        + "if arg == 'plan' and os.path.exists(PLAN):\n"
        + "    os.makedirs('target', exist_ok=True)\n"
        + "    with open(PLAN, encoding='utf-8') as src:\n"
        + "        text = src.read()\n"
        + "    with open(os.path.join('target', 'plan.json'), 'w', encoding='utf-8') as dst:\n"
        + "        dst.write(text)\n"
        + "if arg == 'apply' and os.path.exists(TEMPLATE) and os.path.exists('profiles.yml'):\n"
        + "    target = None\n"
        + "    with open('profiles.yml', encoding='utf-8') as p:\n"
        + "        for line in p:\n"
        + "            s = line.strip()\n"
        + "            if s.startswith('path:'):\n"
        + "                target = s[len('path:'):].strip().strip(chr(39)).strip(chr(34))\n"
        + "    if target:\n"
        + "        shutil.copyfile(TEMPLATE, target)\n"
        + "if arg == 'test':\n"
        + "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        + "sys.exit(0)\n"
    )
    dmt = tmp_path / "fake_dmt"
    dmt.write_text(script, encoding="utf-8")
    dmt.chmod(dmt.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))
    return w, log_path, plan_path


def _run(w, log_path, capsys):
    if os.path.exists(log_path):
        os.remove(log_path)
    capsys.readouterr()
    code = build_task.main(["build", "--workspace", str(w), "--force"])
    out, err = capsys.readouterr()
    log = []
    if os.path.exists(log_path):
        with open(log_path, encoding="utf-8") as f:
            log = [line for line in f.read().splitlines() if line]
    return code, out, err, log


def _write_plan(plan_path, kind, detail):
    step = {"kind": kind, "relation_key": "public.t", "reasons": [{"detail": detail}]}
    with open(plan_path, "w", encoding="utf-8") as f:
        f.write(json.dumps({"steps": [step]}))


NO_ROOM = [
    ("create_table", {}),
    ("drop_table", {}),
    ("drop_column", {}),
    ("alter_column_comment", {}),
    ("add_column", {"requires_empty_table": False}),
    ("alter_column_type", {"change": "widening"}),
    ("alter_column_nullable", {"nullable": True}),
]

NEEDS_ROOM = [
    ("add_column", {"requires_empty_table": True}),
    ("alter_column_type", {"change": "incompatible"}),
    ("alter_column_type", {"change": "narrowing"}),
    ("alter_column_nullable", {"nullable": False}),
    ("add_constraint", {}),
    ("rebuild_table", {}),
]


def _assert_no_room_result(code, out, err, log):
    assert code == 1, (out, err)
    assert log == ["compile", "plan", "apply"], (log, err)
    assert "Emptied" not in out
    assert "factpull: load failed: " in err
    assert "the tables are empty" not in err


def test_no_plan_file_does_not_empty(tmp_path, monkeypatch, capsys):
    w, log_path, plan_path = _setup(tmp_path, monkeypatch)
    assert not os.path.exists(plan_path)
    code, out, err, log = _run(w, log_path, capsys)
    _assert_no_room_result(code, out, err, log)


def test_steps_that_need_no_room_do_not_empty(tmp_path, monkeypatch, capsys):
    w, log_path, plan_path = _setup(tmp_path, monkeypatch)
    code, out, err, log = _run(w, log_path, capsys)
    _assert_no_room_result(code, out, err, log)
    for kind, detail in NO_ROOM:
        _write_plan(plan_path, kind, detail)
        code, out, err, log = _run(w, log_path, capsys)
        try:
            _assert_no_room_result(code, out, err, log)
        except AssertionError as e:
            raise AssertionError("case " + repr((kind, detail)) + ": " + str(e))


@pytest.mark.parametrize("kind,detail", NEEDS_ROOM)
def test_steps_that_need_room_empty_first_and_fail(tmp_path, monkeypatch, capsys, kind, detail):
    w, log_path, plan_path = _setup(tmp_path, monkeypatch)
    _write_plan(plan_path, kind, detail)
    build_json = w / ".factpull" / "build.json"
    build_json.parent.mkdir(parents=True, exist_ok=True)
    build_json.write_text(
        json.dumps(
            {"config_sha256": "0" * 64, "factpull": "unknown", "ledger_sha256": "0" * 64},
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    code, out, err, log = _run(w, log_path, capsys)
    assert code == 1, (out, err)
    assert log == ["compile", "plan"], (log, err)
    assert "factpull: load failed: " in err
    assert "the tables are empty" not in err
    assert not build_json.exists()