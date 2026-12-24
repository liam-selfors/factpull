# hotdocs-criterion: sha256:cb09cd1bfcfc091bd458c9cc07bacb676111a389f7fcdb336e069443624ad8b9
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


def make_workspace(tmp_path, monkeypatch):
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
        "postgres_url = " + json.dumps(url) + "\n"
        "duckdb_path = " + json.dumps(str(tmp_path / "factpull.duckdb")) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")

    log = tmp_path / "dmt.log"
    plan = tmp_path / "plan.json"
    template = tmp_path / "template.duckdb"
    script = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log)) + "\n"
        "PLAN = " + repr(str(plan)) + "\n"
        "TEMPLATE = " + repr(str(template)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'plan':\n"
        "    if os.path.exists(PLAN):\n"
        "        os.makedirs('target', exist_ok=True)\n"
        "        with open(PLAN, encoding='utf-8') as src:\n"
        "            text = src.read()\n"
        "        with open(os.path.join('target', 'plan.json'), 'w', encoding='utf-8') as dst:\n"
        "            dst.write(text)\n"
        "elif arg == 'apply':\n"
        "    if os.path.exists(TEMPLATE) and os.path.exists('profiles.yml'):\n"
        "        with open('profiles.yml', encoding='utf-8') as pf:\n"
        "            for line in pf:\n"
        "                s = line.strip()\n"
        "                if s.startswith('path:'):\n"
        "                    p = s[len('path:'):].strip().strip('\\'\"')\n"
        "                    shutil.copyfile(TEMPLATE, p)\n"
        "                    break\n"
        "elif arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    dmt = tmp_path / "fake_dmt"
    dmt.write_text(script, encoding="utf-8")
    dmt.chmod(dmt.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))
    monkeypatch.chdir(tmp_path)
    return w, log, plan


def run_once(w, log, capsys):
    if log.exists():
        log.unlink()
    capsys.readouterr()
    code = build_task.main(["build", "--workspace", str(w), "--force"])
    out = capsys.readouterr()
    calls = log.read_text(encoding="utf-8").split() if log.exists() else []
    return code, calls, out.out, out.err


def step_plan(kind, detail):
    return {"steps": [{"kind": kind, "relation_key": "public.t", "reasons": [{"detail": detail}]}]}


def test_no_room_needed_applies_then_load_fails(tmp_path, monkeypatch, capsys):
    w, log, plan = make_workspace(tmp_path, monkeypatch)
    if plan.exists():
        plan.unlink()

    code, calls, out, err = run_once(w, log, capsys)
    assert code == 1, (out, err)
    assert calls == ["compile", "plan", "apply"], (calls, out, err)
    assert "Emptied" not in out
    assert "factpull: load failed: " in err
    assert "the tables are empty" not in err

    cases = [
        ("create_table", {}),
        ("drop_table", {}),
        ("drop_column", {}),
        ("alter_column_comment", {}),
        ("add_column", {"requires_empty_table": False}),
        ("alter_column_type", {"change": "widening"}),
        ("alter_column_nullable", {"nullable": True}),
    ]
    for kind, detail in cases:
        plan.write_text(json.dumps(step_plan(kind, detail)), encoding="utf-8")
        code, calls, out, err = run_once(w, log, capsys)
        assert code == 1, (kind, detail, out, err)
        assert calls == ["compile", "plan", "apply"], (kind, detail, calls, out, err)
        assert "Emptied" not in out, (kind, detail, out)
        assert "factpull: load failed: " in err, (kind, detail, err)
        assert "the tables are empty" not in err, (kind, detail, err)


def test_room_needed_empty_fails_before_apply(tmp_path, monkeypatch, capsys):
    w, log, plan = make_workspace(tmp_path, monkeypatch)
    build_json = w / ".factpull" / "build.json"

    cases = [
        ("add_column", {"requires_empty_table": True}),
        ("alter_column_type", {"change": "incompatible"}),
        ("alter_column_type", {"change": "narrowing"}),
        ("alter_column_nullable", {"nullable": False}),
        ("add_constraint", {}),
        ("rebuild_table", {}),
    ]
    for kind, detail in cases:
        plan.write_text(json.dumps(step_plan(kind, detail)), encoding="utf-8")
        build_json.parent.mkdir(parents=True, exist_ok=True)
        build_json.write_text(
            json.dumps({"config_sha256": "x", "factpull": "x", "ledger_sha256": "x"}, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        code, calls, out, err = run_once(w, log, capsys)
        assert code == 1, (kind, detail, out, err)
        assert calls == ["compile", "plan"], (kind, detail, calls, out, err)
        assert "factpull: load failed: " in err, (kind, detail, err)
        assert "the tables are empty" not in err, (kind, detail, err)
        assert not build_json.exists(), (kind, detail)