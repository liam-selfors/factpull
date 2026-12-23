# hotdocs-criterion: sha256:d2f483dc5fc157bff8eadce0c650070c7412c2949537cbdf3b4881e925ea914c
import json
import os
import socket
import stat
import sys

import pytest

import build_task


def free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def toml_str(value):
    return json.dumps(str(value))


def make_setup(tmp_path, monkeypatch):
    port = free_port()
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    (w / "sources" / "t.csv").write_text("id\n1\n", encoding="utf-8")
    url = "postgresql://factpull@127.0.0.1:" + str(port) + "/factpull"
    config = (
        "[sources]\n"
        + "paths = [" + toml_str("sources") + "]\n"
        + "\n[model]\n"
        + "provider = " + toml_str("none") + "\n"
        + "\n[output]\n"
        + "target = " + toml_str("postgres") + "\n"
        + "postgres_url = " + toml_str(url) + "\n"
        + "duckdb_path = " + toml_str(tmp_path / "factpull.duckdb") + "\n"
    )
    (w / "factpull.toml").write_text(config, encoding="utf-8")

    log = tmp_path / "dmt.log"
    plan = tmp_path / "plan.json"
    template = tmp_path / "template.duckdb"
    script = (
        "#!" + sys.executable + "\n"
        + "import os, sys, shutil\n"
        + "LOG = " + repr(str(log)) + "\n"
        + "PLAN = " + repr(str(plan)) + "\n"
        + "TEMPLATE = " + repr(str(template)) + "\n"
        + "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        + "with open(LOG, 'a') as f:\n"
        + "    f.write(arg + '\\n')\n"
        + "if arg == 'plan' and os.path.exists(PLAN):\n"
        + "    os.makedirs('target', exist_ok=True)\n"
        + "    with open(PLAN, encoding='utf-8') as f:\n"
        + "        text = f.read()\n"
        + "    with open(os.path.join('target', 'plan.json'), 'w', encoding='utf-8') as f:\n"
        + "        f.write(text)\n"
        + "if arg == 'apply' and os.path.exists(TEMPLATE) and os.path.exists('profiles.yml'):\n"
        + "    dest = None\n"
        + "    with open('profiles.yml', encoding='utf-8') as f:\n"
        + "        for line in f:\n"
        + "            s = line.strip()\n"
        + "            if s.startswith('path:'):\n"
        + "                dest = s[len('path:'):].strip().strip(\"'\").strip('\"')\n"
        + "    if dest:\n"
        + "        shutil.copyfile(TEMPLATE, dest)\n"
        + "if arg == 'test':\n"
        + "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        + "sys.exit(0)\n"
    )
    dmt = tmp_path / "fake_dmt"
    dmt.write_text(script, encoding="utf-8")
    dmt.chmod(dmt.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))
    return w, log, plan


def read_log(log):
    if not log.exists():
        return []
    return [line for line in log.read_text(encoding="utf-8").splitlines() if line]


NO_ROOM = [
    None,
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


def write_plan(plan, kind, detail):
    step = {"kind": kind, "relation_key": "public.t", "reasons": [{"detail": detail}]}
    plan.write_text(json.dumps({"steps": [step]}), encoding="utf-8")


@pytest.mark.parametrize("case", NO_ROOM, ids=lambda c: "no-plan" if c is None else c[0] + "-" + json.dumps(c[1]))
def test_plan_without_room_needed_applies_and_load_fails(tmp_path, monkeypatch, capsys, case):
    w, log, plan = make_setup(tmp_path, monkeypatch)
    if case is not None:
        write_plan(plan, case[0], case[1])
    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(w), "--force"])
    out, err = capsys.readouterr()
    assert rc == 1, (out, err)
    assert read_log(log) == ["compile", "plan", "apply"], (out, err)
    assert "Emptied" not in out
    assert "factpull: load failed: " in err
    assert "the tables are empty" not in err


@pytest.mark.parametrize("case", NEEDS_ROOM, ids=lambda c: c[0] + "-" + json.dumps(c[1]))
def test_plan_needing_room_fails_before_apply(tmp_path, monkeypatch, capsys, case):
    w, log, plan = make_setup(tmp_path, monkeypatch)
    write_plan(plan, case[0], case[1])
    build_json = w / ".factpull" / "build.json"
    build_json.parent.mkdir(parents=True, exist_ok=True)
    build_json.write_text(
        json.dumps({"config_sha256": "x", "factpull": "x", "ledger_sha256": "x"}, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    capsys.readouterr()
    rc = build_task.main(["build", "--workspace", str(w), "--force"])
    out, err = capsys.readouterr()
    assert rc == 1, (out, err)
    assert read_log(log) == ["compile", "plan"], (out, err)
    assert "factpull: load failed: " in err
    assert "the tables are empty" not in err
    assert not build_json.exists()