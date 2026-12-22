# hotdocs-criterion: sha256:6b0b86fca6b68e69825259f4c3a2162d5c5ec0c8d75662ff9387d621d1a23364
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


def write_fake_dmt(tmp_path, log_path, plan_src, template):
    script_path = tmp_path / "fake_dmt.py"
    source = (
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
        "if arg == 'plan' and os.path.exists(PLAN):\n"
        "    with open(PLAN, 'r', encoding='utf-8') as src:\n"
        "        text = src.read()\n"
        "    os.makedirs('target', exist_ok=True)\n"
        "    with open(os.path.join('target', 'plan.json'), 'w', encoding='utf-8') as dst:\n"
        "        dst.write(text)\n"
        "if arg == 'apply' and os.path.exists(TEMPLATE) and os.path.exists('profiles.yml'):\n"
        "    with open('profiles.yml', 'r', encoding='utf-8') as pf:\n"
        "        for line in pf:\n"
        "            s = line.strip()\n"
        "            if s.startswith('path:'):\n"
        "                p = s[len('path:'):].strip().strip('\"').strip(\"'\")\n"
        "                shutil.copyfile(TEMPLATE, p)\n"
        "                break\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script_path.write_text(source, encoding="utf-8")
    mode = os.stat(script_path).st_mode
    os.chmod(script_path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script_path


def make_workspace(tmp_path):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    (w / "sources" / "t.csv").write_text("id\n1\n", encoding="utf-8")
    port = free_port()
    url = "postgresql://factpull@127.0.0.1:" + str(port) + "/factpull"
    duckdb_path = str(tmp_path / "factpull.duckdb")
    toml = (
        "[model]\n"
        "provider = \"none\"\n"
        "\n"
        "[output]\n"
        "target = \"postgres\"\n"
        "postgres_url = " + json.dumps(url) + "\n"
        "duckdb_path = " + json.dumps(duckdb_path) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    return w


def read_log(log_path):
    if not log_path.exists():
        return []
    return [line for line in log_path.read_text(encoding="utf-8").splitlines() if line]


def test_ac_build_015(tmp_path, monkeypatch, capsys):
    log_path = tmp_path / "dmt.log"
    plan_src = tmp_path / "plan.json"
    template = tmp_path / "template.duckdb"
    script = write_fake_dmt(tmp_path, log_path, plan_src, template)
    monkeypatch.setenv("FACTPULL_DMT", str(script))
    monkeypatch.delenv("FACTPULL_PG_PASSWORD", raising=False)

    w = make_workspace(tmp_path)
    build_json = w / ".factpull" / "build.json"

    def run(plan):
        if log_path.exists():
            log_path.unlink()
        if plan is None:
            if plan_src.exists():
                plan_src.unlink()
        else:
            plan_src.write_text(json.dumps(plan), encoding="utf-8")
        capsys.readouterr()
        code = build_task.main(["build", "--workspace", str(w), "--force"])
        out, err = capsys.readouterr()
        return code, read_log(log_path), out, err

    def step(kind, detail):
        return {"steps": [{"kind": kind, "relation_key": "public.t",
                           "reasons": [{"detail": detail}]}]}

    # Builds that do not need room: apply runs, then the load fails.
    no_room = [None] + [
        step("create_table", {}),
        step("drop_table", {}),
        step("drop_column", {}),
        step("alter_column_comment", {}),
        step("add_column", {"requires_empty_table": False}),
        step("alter_column_type", {"change": "widening"}),
        step("alter_column_nullable", {"nullable": True}),
    ]
    for plan in no_room:
        code, log, out, err = run(plan)
        assert code == 1, (plan, code, out, err)
        assert log == ["compile", "plan", "apply"], (plan, log, err)
        assert "Emptied" not in out, (plan, out)
        assert "factpull: load failed: " in err, (plan, err)
        assert "the tables are empty" not in err, (plan, err)

    # Builds that need room: emptying fails, apply is not run.
    needs_room = [
        step("add_column", {"requires_empty_table": True}),
        step("alter_column_type", {"change": "incompatible"}),
        step("alter_column_type", {"change": "narrowing"}),
        step("alter_column_nullable", {"nullable": False}),
        step("add_constraint", {}),
        step("rebuild_table", {}),
    ]
    for plan in needs_room:
        build_json.parent.mkdir(parents=True, exist_ok=True)
        build_json.write_text(
            json.dumps({"config_sha256": "0" * 64, "factpull": "unknown",
                        "ledger_sha256": "0" * 64}, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        assert build_json.exists()
        code, log, out, err = run(plan)
        assert code == 1, (plan, code, out, err)
        assert log == ["compile", "plan"], (plan, log, err)
        assert "factpull: load failed: " in err, (plan, err)
        assert "the tables are empty" not in err, (plan, err)
        assert not build_json.exists(), plan