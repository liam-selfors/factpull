# hotdocs-criterion: sha256:590dc674177305733262cd6a6c03995c488ee90242397295f8b9cb16f6f1c25f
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


def _make_fake_dmt(tmp_path, log_path, plan_src, template):
    script = tmp_path / "fake_dmt"
    src = (
        "#!" + sys.executable + "\n"
        "import os\n"
        "import shutil\n"
        "import sys\n"
        "LOG = " + repr(str(log_path)) + "\n"
        "PLAN = " + repr(str(plan_src)) + "\n"
        "TEMPLATE = " + repr(str(template)) + "\n"
        "arg = sys.argv[1] if len(sys.argv) > 1 else ''\n"
        "with open(LOG, 'a') as f:\n"
        "    f.write(arg + '\\n')\n"
        "if arg == 'plan' and os.path.exists(PLAN):\n"
        "    os.makedirs('target', exist_ok=True)\n"
        "    with open(PLAN, 'r', encoding='utf-8') as f:\n"
        "        text = f.read()\n"
        "    with open(os.path.join('target', 'plan.json'), 'w', encoding='utf-8') as f:\n"
        "        f.write(text)\n"
        "if arg == 'apply' and os.path.exists(TEMPLATE):\n"
        "    path = None\n"
        "    if os.path.exists('profiles.yml'):\n"
        "        with open('profiles.yml', 'r', encoding='utf-8') as f:\n"
        "            for line in f:\n"
        "                s = line.strip()\n"
        "                if s.startswith('path:'):\n"
        "                    path = s[5:].strip().strip('\"').strip(\"'\")\n"
        "    if path:\n"
        "        shutil.copyfile(TEMPLATE, path)\n"
        "if arg == 'test':\n"
        "    print('Tests: 1 passed, 0 failed, 0 errored')\n"
        "sys.exit(0)\n"
    )
    script.write_text(src, encoding="utf-8")
    script.chmod(script.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return script


def _make_workspace(tmp_path):
    w = tmp_path / "ws"
    (w / "sources").mkdir(parents=True)
    (w / "sources" / "t.csv").write_text("id\n1\n", encoding="utf-8")
    port = _free_port()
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


def test_ac_build_015_empties_only_when_plan_needs_room(tmp_path, monkeypatch, capsys):
    log_path = tmp_path / "dmt.log"
    plan_src = tmp_path / "plan.json"
    template = tmp_path / "template.duckdb"
    fake = _make_fake_dmt(tmp_path, log_path, plan_src, template)
    monkeypatch.setenv("FACTPULL_DMT", str(fake))
    monkeypatch.delenv("FACTPULL_PG_PASSWORD", raising=False)

    w = _make_workspace(tmp_path)
    argv = ["build", "--workspace", str(w), "--force"]
    build_json = w / ".factpull" / "build.json"

    def step(kind, detail):
        return {"kind": kind, "relation_key": "public.t", "reasons": [{"detail": detail}]}

    # First group: no plan.json, then plans that do not need room.
    no_room = [
        None,
        ("create_table", {}),
        ("drop_table", {}),
        ("drop_column", {}),
        ("alter_column_comment", {}),
        ("add_column", {"requires_empty_table": False}),
        ("alter_column_type", {"change": "widening"}),
        ("alter_column_nullable", {"nullable": True}),
    ]
    capsys.readouterr()
    for case in no_room:
        if case is None:
            if plan_src.exists():
                plan_src.unlink()
        else:
            plan_src.write_text(json.dumps({"steps": [step(case[0], case[1])]}), encoding="utf-8")
        if log_path.exists():
            log_path.unlink()

        rc = build_task.main(argv)
        out, err = capsys.readouterr()

        assert rc == 1, (case, out, err)
        assert _read_log(log_path) == ["compile", "plan", "apply"], (case, out, err)
        assert "Emptied" not in out, (case, out)
        assert "factpull: load failed: " in err, (case, err)
        assert "the tables are empty" not in err, (case, err)

    # Second group: plans that need room; build.json written by the test first.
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
        if log_path.exists():
            log_path.unlink()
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

        rc = build_task.main(argv)
        out, err = capsys.readouterr()

        assert rc == 1, (kind, detail, out, err)
        assert _read_log(log_path) == ["compile", "plan"], (kind, detail, out, err)
        assert "factpull: load failed: " in err, (kind, detail, err)
        assert "the tables are empty" not in err, (kind, detail, err)
        assert not build_json.exists(), (kind, detail)