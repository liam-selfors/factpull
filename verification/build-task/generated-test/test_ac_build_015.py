# hotdocs-criterion: sha256:d55643e70e799e0c41dfbcd8693c36bc7c9f47ba9a15296625a0f2b4652cb85a
import json
import os
import socket
import stat
import sys

import build_task


def _free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def _write_fake_dmt(tmp_path, log_path, plan_src):
    template = str(tmp_path / "template.duckdb")
    src = (
        "#!" + sys.executable + "\n"
        "import os, sys, shutil\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "PLAN = " + repr(str(plan_src)) + "\n"
        "TEMPLATE = " + repr(template) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'plan' and os.path.exists(PLAN):\n"
        "    os.makedirs('target', exist_ok=True)\n"
        "    with open(PLAN, encoding='utf-8') as s:\n"
        "        text = s.read()\n"
        "    with open(os.path.join('target', 'plan.json'), 'w', encoding='utf-8') as d:\n"
        "        d.write(text)\n"
        "if arg == 'apply' and os.path.exists(TEMPLATE) and os.path.exists('profiles.yml'):\n"
        "    with open('profiles.yml', encoding='utf-8') as p:\n"
        "        for line in p:\n"
        "            stripped = line.strip()\n"
        "            if stripped.startswith('path:'):\n"
        "                target = stripped[len('path:'):].strip().strip('\\'\"')\n"
        "                shutil.copyfile(TEMPLATE, target)\n"
        "                break\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    path = tmp_path / "fake_dmt"
    path.write_text(src, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


def _make_workspace(tmp_path, port):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    (w / "sources" / "t.csv").write_text("id\n1\n", encoding="utf-8")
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
    return w


def _read_log(log_path):
    if not log_path.exists():
        return []
    return [line for line in log_path.read_text(encoding="utf-8").splitlines() if line]


def test_ac_build_015(tmp_path, monkeypatch, capsys):
    port = _free_port()
    w = _make_workspace(tmp_path, port)
    log_path = tmp_path / "dmt.log"
    plan_src = tmp_path / "plan.json"
    dmt = _write_fake_dmt(tmp_path, log_path, plan_src)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))
    monkeypatch.delenv("FACTPULL_PG_PASSWORD", raising=False)
    monkeypatch.chdir(tmp_path)

    argv = ["build", "--workspace", str(w), "--force"]

    def run():
        if log_path.exists():
            log_path.unlink()
        capsys.readouterr()
        code = build_task.main(list(argv))
        out = capsys.readouterr()
        return code, _read_log(log_path), out.out, out.err

    def step(kind, detail):
        return {"kind": kind, "relation_key": "public.t", "reasons": [{"detail": detail}]}

    # No plan.json at all: no step needs room.
    assert not plan_src.exists()
    code, log, out, err = run()
    assert code == 1, (out, err)
    assert log == ["compile", "plan", "apply"], (log, err)
    assert "Emptied" not in out
    assert "factpull: load failed: " in err
    assert "the tables are empty" not in err

    no_room = [
        ("create_table", {}),
        ("drop_table", {}),
        ("drop_column", {}),
        ("alter_column_comment", {}),
        ("add_column", {"requires_empty_table": False}),
        ("alter_column_type", {"change": "widening"}),
        ("alter_column_nullable", {"nullable": True}),
    ]
    for kind, detail in no_room:
        plan_src.write_text(json.dumps({"steps": [step(kind, detail)]}), encoding="utf-8")
        code, log, out, err = run()
        assert code == 1, (kind, detail, out, err)
        assert log == ["compile", "plan", "apply"], (kind, detail, log, err)
        assert "Emptied" not in out, (kind, detail, out)
        assert "factpull: load failed: " in err, (kind, detail, err)
        assert "the tables are empty" not in err, (kind, detail, err)

    needs_room = [
        ("add_column", {"requires_empty_table": True}),
        ("alter_column_type", {"change": "incompatible"}),
        ("alter_column_type", {"change": "narrowing"}),
        ("alter_column_nullable", {"nullable": False}),
        ("add_constraint", {}),
        ("rebuild_table", {}),
    ]
    build_json = w / ".factpull" / "build.json"
    for kind, detail in needs_room:
        plan_src.write_text(json.dumps({"steps": [step(kind, detail)]}), encoding="utf-8")
        build_json.parent.mkdir(parents=True, exist_ok=True)
        build_json.write_text(
            json.dumps({"config_sha256": "x", "factpull": "x", "ledger_sha256": "x"}) + "\n",
            encoding="utf-8",
        )
        assert build_json.exists()
        code, log, out, err = run()
        assert code == 1, (kind, detail, out, err)
        assert log == ["compile", "plan"], (kind, detail, log, err)
        assert "factpull: load failed: " in err, (kind, detail, err)
        assert "the tables are empty" not in err, (kind, detail, err)
        assert not build_json.exists(), (kind, detail)