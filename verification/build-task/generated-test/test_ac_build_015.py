# hotdocs-criterion: sha256:8f4890b7c6c7bd3a5ddc15389ba70659a06e60d43b2decf8b2105a0afba5acbf
import json
import os
import socket
import stat
import sys

import build_task


def free_port():
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def make_fake_dmt(tmp_path, log_path, plan_src):
    script = tmp_path / "fake_dmt.py"
    template = tmp_path / "template.duckdb"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "PLAN = " + repr(str(plan_src)) + "\n"
        "TEMPLATE = " + repr(str(template)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a', encoding='utf-8') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'plan':\n"
        "    if os.path.exists(PLAN):\n"
        "        with open(PLAN, encoding='utf-8') as f:\n"
        "            text = f.read()\n"
        "        os.makedirs('target', exist_ok=True)\n"
        "        with open(os.path.join('target', 'plan.json'), 'w', encoding='utf-8') as f:\n"
        "            f.write(text)\n"
        "elif arg == 'apply':\n"
        "    if os.path.exists(TEMPLATE) and os.path.exists('profiles.yml'):\n"
        "        dest = None\n"
        "        with open('profiles.yml', encoding='utf-8') as f:\n"
        "            for line in f:\n"
        "                s = line.strip()\n"
        "                if s.startswith('path:'):\n"
        "                    dest = s[len('path:'):].strip().strip(chr(39)).strip(chr(34))\n"
        "                    break\n"
        "        if dest:\n"
        "            shutil.copyfile(TEMPLATE, dest)\n"
        "elif arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def make_workspace(tmp_path, port):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    (w / "sources" / "t.csv").write_text("id\n1\n", encoding="utf-8")
    url = "postgresql://factpull@127.0.0.1:" + str(port) + "/factpull"
    toml = (
        "[model]\n"
        "provider = " + repr("none") + "\n"
        "\n"
        "[sources]\n"
        "paths = [" + repr("sources") + "]\n"
        "\n"
        "[output]\n"
        "target = " + repr("postgres") + "\n"
        "postgres_url = " + repr(url) + "\n"
        "duckdb_path = " + repr(str(tmp_path / "factpull.duckdb")) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    return w


def read_log(log_path):
    if not log_path.exists():
        return []
    return [line for line in log_path.read_text(encoding="utf-8").splitlines() if line]


def test_ac_build_015(tmp_path, monkeypatch, capsys):
    port = free_port()
    w = make_workspace(tmp_path, port)
    log_path = tmp_path / "dmt.log"
    plan_src = tmp_path / "plan.json"
    dmt = make_fake_dmt(tmp_path, log_path, plan_src)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))
    monkeypatch.delenv("FACTPULL_PG_PASSWORD", raising=False)

    argv = ["build", "--workspace", str(w), "--force"]
    build_json = w / ".factpull" / "build.json"

    def run_once():
        if log_path.exists():
            log_path.unlink()
        capsys.readouterr()
        code = build_task.main(list(argv))
        out, err = capsys.readouterr()
        return code, read_log(log_path), out, err

    def set_plan(kind, detail):
        step = {"kind": kind, "relation_key": "public.t", "reasons": [{"detail": detail}]}
        plan_src.write_text(json.dumps({"steps": [step]}), encoding="utf-8")

    # No plan file at all: no step needs room.
    assert not plan_src.exists()
    code, log, out, err = run_once()
    assert code == 1, (out, err)
    assert log == ["compile", "plan", "apply"], (log, out, err)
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
        set_plan(kind, detail)
        code, log, out, err = run_once()
        label = (kind, detail, out, err)
        assert code == 1, label
        assert log == ["compile", "plan", "apply"], (log, label)
        assert "Emptied" not in out, label
        assert "factpull: load failed: " in err, label
        assert "the tables are empty" not in err, label

    needs_room = [
        ("add_column", {"requires_empty_table": True}),
        ("alter_column_type", {"change": "incompatible"}),
        ("alter_column_type", {"change": "narrowing"}),
        ("alter_column_nullable", {"nullable": False}),
        ("add_constraint", {}),
        ("rebuild_table", {}),
    ]
    for kind, detail in needs_room:
        set_plan(kind, detail)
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
        assert build_json.exists()
        code, log, out, err = run_once()
        label = (kind, detail, out, err)
        assert code == 1, label
        assert log == ["compile", "plan"], (log, label)
        assert "factpull: load failed: " in err, label
        assert "the tables are empty" not in err, label
        assert not os.path.exists(str(build_json)), label