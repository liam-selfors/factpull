# hotdocs-criterion: sha256:c8882dd46276f5ef9d13365e4324dcc60890e174d065cf53c5f5392a51d96f32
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


def make_setup(tmp_path, monkeypatch):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    (w / "sources" / "t.csv").write_text("id\n1\n", encoding="utf-8")
    port = free_port()
    url = "postgresql://factpull@127.0.0.1:" + str(port) + "/factpull"
    toml = (
        "[sources]\n"
        "paths = [\"sources\"]\n"
        "\n"
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"postgres\"\n"
        "duckdb_path = " + json.dumps(str(tmp_path / "factpull.duckdb")) + "\n"
        "postgres_url = " + json.dumps(url) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    log = tmp_path / "dmt.log"
    plan_src = tmp_path / "plan.json"
    template = tmp_path / "template.duckdb"
    script = (
        "#!" + sys.executable + "\n"
        "import os, sys, shutil\n"
        "log = " + repr(str(log)) + "\n"
        "plan_src = " + repr(str(plan_src)) + "\n"
        "template = " + repr(str(template)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(log, 'a') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'plan':\n"
        "    if os.path.exists(plan_src):\n"
        "        os.makedirs('target', exist_ok=True)\n"
        "        with open(plan_src, encoding='utf-8') as f:\n"
        "            text = f.read()\n"
        "        with open(os.path.join('target', 'plan.json'), 'w', encoding='utf-8') as f:\n"
        "            f.write(text)\n"
        "elif arg == 'apply':\n"
        "    if os.path.exists(template) and os.path.exists('profiles.yml'):\n"
        "        with open('profiles.yml', encoding='utf-8') as f:\n"
        "            lines = f.read().splitlines()\n"
        "        for line in lines:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                p = s[5:].strip().strip(" + repr("'\"") + ")\n"
        "                shutil.copyfile(template, p)\n"
        "                break\n"
        "elif arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    dmt = tmp_path / "fake_dmt"
    dmt.write_text(script, encoding="utf-8")
    dmt.chmod(dmt.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))
    return w, log, plan_src


def run_build(w, log, capsys):
    if log.exists():
        log.unlink()
    capsys.readouterr()
    code = build_task.main(["build", "--workspace", str(w), "--force"])
    out, err = capsys.readouterr()
    calls = log.read_text(encoding="utf-8").splitlines() if log.exists() else []
    return code, calls, out, err


def write_plan(plan_src, kind, detail):
    step = {"kind": kind, "relation_key": "public.t", "reasons": [{"detail": detail}]}
    plan_src.write_text(json.dumps({"steps": [step]}), encoding="utf-8")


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


def check_no_room(code, calls, out, err, label):
    assert code == 1, (label, code, out, err)
    assert calls == ["compile", "plan", "apply"], (label, calls, err)
    assert "Emptied" not in out, (label, out)
    assert "factpull: load failed: " in err, (label, err)
    assert "the tables are empty" not in err, (label, err)


def test_plans_without_room_need_touch_no_rows(tmp_path, monkeypatch, capsys):
    w, log, plan_src = make_setup(tmp_path, monkeypatch)

    assert not plan_src.exists()
    code, calls, out, err = run_build(w, log, capsys)
    check_no_room(code, calls, out, err, "no plan.json")

    for kind, detail in NO_ROOM:
        write_plan(plan_src, kind, detail)
        code, calls, out, err = run_build(w, log, capsys)
        check_no_room(code, calls, out, err, (kind, detail))


def test_plans_needing_room_fail_to_empty_and_remove_build_json(tmp_path, monkeypatch, capsys):
    w, log, plan_src = make_setup(tmp_path, monkeypatch)
    build_json = w / ".factpull" / "build.json"

    for kind, detail in NEEDS_ROOM:
        write_plan(plan_src, kind, detail)
        build_json.parent.mkdir(parents=True, exist_ok=True)
        build_json.write_text(
            json.dumps({"config_sha256": "x", "factpull": "x", "ledger_sha256": "x"}) + "\n",
            encoding="utf-8",
        )
        assert build_json.exists()
        code, calls, out, err = run_build(w, log, capsys)
        label = (kind, detail)
        assert code == 1, (label, code, out, err)
        assert calls == ["compile", "plan"], (label, calls, err)
        assert "factpull: load failed: " in err, (label, err)
        assert "the tables are empty" not in err, (label, err)
        assert not build_json.exists(), label