# hotdocs-criterion: sha256:e4d7f3afba501092530a0f0cb31d73eca57e7dd00011f3879cd9b6e6b41ea725
import json
import os
import socket
import stat
import sys

import build_task


def toml_str(value):
    return json.dumps(value)


def free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def make_workspace(tmp_path, port):
    w = tmp_path / "ws"
    (w / "sources").mkdir(parents=True)
    (w / "sources" / "t.csv").write_text("id\n1\n", encoding="utf-8")
    url = "postgresql://factpull@127.0.0.1:" + str(port) + "/factpull"
    text = (
        "[sources]\n"
        + "paths = [\"sources\"]\n"
        + "\n"
        + "[model]\n"
        + "provider = \"none\"\n"
        + "\n"
        + "[output]\n"
        + "target = \"postgres\"\n"
        + "duckdb_path = " + toml_str(str(tmp_path / "factpull.duckdb")) + "\n"
        + "postgres_url = " + toml_str(url) + "\n"
    )
    (w / "factpull.toml").write_text(text, encoding="utf-8")
    return w


def make_fake_dmt(tmp_path):
    log_path = tmp_path / "dmt.log"
    plan_src = tmp_path / "plan.json"
    template = tmp_path / "template.duckdb"
    script = tmp_path / "fake_dmt.py"
    src = (
        "#!" + sys.executable + "\n"
        + "import os, shutil, sys\n"
        + "LOG = " + repr(str(log_path)) + "\n"
        + "PLAN = " + repr(str(plan_src)) + "\n"
        + "TEMPLATE = " + repr(str(template)) + "\n"
        + "cmd = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        + "with open(LOG, 'a', encoding='utf-8') as f:\n"
        + "    f.write(cmd + '\\n')\n"
        + "if cmd == 'plan':\n"
        + "    if os.path.exists(PLAN):\n"
        + "        os.makedirs('target', exist_ok=True)\n"
        + "        with open(PLAN, 'r', encoding='utf-8') as f:\n"
        + "            data = f.read()\n"
        + "        with open(os.path.join('target', 'plan.json'), 'w', encoding='utf-8') as f:\n"
        + "            f.write(data)\n"
        + "elif cmd == 'apply':\n"
        + "    if os.path.exists(TEMPLATE) and os.path.exists('profiles.yml'):\n"
        + "        with open('profiles.yml', 'r', encoding='utf-8') as f:\n"
        + "            for line in f:\n"
        + "                s = line.strip()\n"
        + "                if s.startswith('path:'):\n"
        + "                    p = s[len('path:'):].strip().strip(\"'\").strip('\"')\n"
        + "                    shutil.copyfile(TEMPLATE, p)\n"
        + "                    break\n"
        + "elif cmd == 'test':\n"
        + "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        + "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script, log_path, plan_src


def read_log(log_path):
    if not log_path.exists():
        return []
    return [line for line in log_path.read_text(encoding="utf-8").splitlines() if line]


def test_ac_build_015(tmp_path, monkeypatch, capsys):
    port = free_port()
    w = make_workspace(tmp_path, port)
    script, log_path, plan_src = make_fake_dmt(tmp_path)
    monkeypatch.setenv("FACTPULL_DMT", str(script))
    build_json = w / ".factpull" / "build.json"
    argv = ["build", "--workspace", str(w), "--force"]

    def step(kind, detail):
        return {"kind": kind, "relation_key": "public.t", "reasons": [{"detail": detail}]}

    def run_once():
        if log_path.exists():
            log_path.unlink()
        capsys.readouterr()
        code = build_task.main(list(argv))
        out = capsys.readouterr()
        return code, read_log(log_path), out.out, out.err

    # First: no plan.json at all.
    assert not plan_src.exists()
    code, log, out, err = run_once()
    assert code == 1, (code, out, err)
    assert log == ["compile", "plan", "apply"], (log, out, err)
    assert "Emptied" not in out, out
    assert "factpull: load failed: " in err, err
    assert "the tables are empty" not in err, err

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
        code, log, out, err = run_once()
        assert code == 1, (kind, detail, code, out, err)
        assert log == ["compile", "plan", "apply"], (kind, detail, log, out, err)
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
    for kind, detail in needs_room:
        plan_src.write_text(json.dumps({"steps": [step(kind, detail)]}), encoding="utf-8")
        build_json.parent.mkdir(parents=True, exist_ok=True)
        build_json.write_text(
            json.dumps({"config_sha256": "0" * 64, "factpull": "unknown", "ledger_sha256": "0" * 64},
                       indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        assert build_json.exists()
        code, log, out, err = run_once()
        assert code == 1, (kind, detail, code, out, err)
        assert log == ["compile", "plan"], (kind, detail, log, out, err)
        assert "factpull: load failed: " in err, (kind, detail, err)
        assert "the tables are empty" not in err, (kind, detail, err)
        assert not build_json.exists(), (kind, detail)