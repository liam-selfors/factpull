# hotdocs-criterion: sha256:692739042698ed8d069a0c51e806786ae6a22f0421fc1ab0c4755039ddd8d9d3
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
    lines = [
        "#!" + sys.executable,
        "import os, shutil, sys",
        "LOG = " + repr(str(log_path)),
        "PLAN_SRC = " + repr(str(plan_src)),
        "TEMPLATE = " + repr(template),
        "cmd = sys.argv[1] if len(sys.argv) > 1 else ''",
        "with open(LOG, 'a', encoding='utf-8') as f:",
        "    f.write(cmd + '\\n')",
        "if cmd == 'plan':",
        "    if os.path.exists(PLAN_SRC):",
        "        os.makedirs('target', exist_ok=True)",
        "        with open(PLAN_SRC, 'r', encoding='utf-8') as f:",
        "            text = f.read()",
        "        with open(os.path.join('target', 'plan.json'), 'w', encoding='utf-8') as f:",
        "            f.write(text)",
        "elif cmd == 'apply':",
        "    if os.path.exists(TEMPLATE) and os.path.exists('profiles.yml'):",
        "        dest = None",
        "        with open('profiles.yml', 'r', encoding='utf-8') as f:",
        "            for line in f:",
        "                s = line.strip()",
        "                if s.startswith('path:'):",
        "                    dest = s[len('path:'):].strip().strip(\"'\").strip('\"')",
        "        if dest:",
        "            shutil.copyfile(TEMPLATE, dest)",
        "elif cmd == 'test':",
        "    print('Tests: 1 passed, 0 failed, 0 errored')",
        "sys.exit(0)",
        "",
    ]
    path = tmp_path / "fake_dmt"
    path.write_text("\n".join(lines), encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


def _make_workspace(tmp_path):
    w = tmp_path / "w"
    (w / "sources").mkdir(parents=True)
    (w / "sources" / "t.csv").write_text("id\n1\n", encoding="utf-8")
    port = _free_port()
    url = "postgresql://factpull@127.0.0.1:" + str(port) + "/factpull"
    toml = (
        "[sources]\n"
        + "paths = [" + json.dumps("sources") + "]\n"
        + "\n[model]\n"
        + "provider = " + json.dumps("none") + "\n"
        + "\n[output]\n"
        + "target = " + json.dumps("postgres") + "\n"
        + "duckdb_path = " + json.dumps(str(tmp_path / "factpull.duckdb")) + "\n"
        + "postgres_url = " + json.dumps(url) + "\n"
    )
    (w / "factpull.toml").write_text(toml, encoding="utf-8")
    return w


def _read_log(log_path):
    if not log_path.exists():
        return []
    return [l for l in log_path.read_text(encoding="utf-8").splitlines() if l]


def _step(kind, detail):
    return {"kind": kind, "relation_key": "public.t", "reasons": [{"detail": detail}]}


def test_ac_build_015(tmp_path, monkeypatch, capsys):
    log_path = tmp_path / "dmt.log"
    plan_src = tmp_path / "plan.json"
    dmt = _write_fake_dmt(tmp_path, log_path, plan_src)
    monkeypatch.setenv("FACTPULL_DMT", str(dmt))
    monkeypatch.setenv("PGCONNECT_TIMEOUT", "5")
    w = _make_workspace(tmp_path)
    build_json = w / ".factpull" / "build.json"

    def run():
        if log_path.exists():
            log_path.unlink()
        capsys.readouterr()
        code = build_task.main(["build", "--workspace", str(w), "--force"])
        out, err = capsys.readouterr()
        return code, _read_log(log_path), out, err

    # No plan file at all.
    assert not plan_src.exists()
    code, log, out, err = run()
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
        plan_src.write_text(json.dumps({"steps": [_step(kind, detail)]}), encoding="utf-8")
        code, log, out, err = run()
        assert code == 1, (kind, detail, out, err)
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
        plan_src.write_text(json.dumps({"steps": [_step(kind, detail)]}), encoding="utf-8")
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
        code, log, out, err = run()
        assert code == 1, (kind, detail, out, err)
        assert log == ["compile", "plan"], (kind, detail, log, out, err)
        assert "factpull: load failed: " in err, (kind, detail, err)
        assert "the tables are empty" not in err, (kind, detail, err)
        assert not build_json.exists(), (kind, detail)