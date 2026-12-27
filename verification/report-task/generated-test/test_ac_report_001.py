# hotdocs-criterion: sha256:a21c08c4f4a356e7d2a5357a9745afccc4a32da264eaf961a6d9b6eecc5d1f3c
import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

import report_task


REPORT_USAGE = (
    "factpull: usage: factpull report [--since YYYY-MM-DD] [--until YYYY-MM-DD] "
    "[--json] [--workspace DIR]\n"
)
REVIEW_USAGE = (
    "factpull: usage: factpull review [--below CONFIDENCE] [--json] [--workspace DIR]\n"
)

REPORT_BAD = [
    ["report", "--since"],
    ["report", "--json", "--json"],
    ["report", "extra"],
    ["report", "--bogus"],
    ["report", "--since", "2026-02-30"],
    ["report", "--until", "21-12-2026"],
    ["report", "--since", "2026-12-21", "--until", "2026-12-20"],
]

REVIEW_BAD = [
    ["review", "--below"],
    ["review", "--below", "0"],
    ["review", "--below", "1.5"],
    ["review", "--below", "abc"],
    ["review", "--below", "0.5", "--below", "0.6"],
    ["review", "x"],
]


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _gen_dir():
    return next(p for p in Path(report_task.__file__).resolve().parents if p.name == "gen")


def _repo_root():
    return str(_gen_dir().parent)


def _fp_config():
    base = _gen_dir() / "fp-config"
    path = base / "fp_config.py"
    if not path.is_file():
        path = base / "fp_config" / "__init__.py"
    existing = sys.modules.get("fp_config")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except OSError:
            pass
    return load_module(str(path), "fp_config")


@pytest.mark.parametrize("argv", REPORT_BAD)
def test_report_usage_errors(argv, tmp_path, capsys, monkeypatch):
    e = tmp_path / "e"
    e.mkdir()
    monkeypatch.chdir(tmp_path)
    code = report_task.main(argv + ["--workspace", str(e)], repo_root=_repo_root(),
                            now="2026-12-27T12:00:00Z")
    out, err = capsys.readouterr()
    assert code == 3
    assert out == ""
    assert err == REPORT_USAGE


@pytest.mark.parametrize("argv", REVIEW_BAD)
def test_review_usage_errors(argv, tmp_path, capsys, monkeypatch):
    e = tmp_path / "e"
    e.mkdir()
    monkeypatch.chdir(tmp_path)
    code = report_task.main(argv + ["--workspace", str(e)], repo_root=_repo_root(),
                            now="2026-12-27T12:00:00Z")
    out, err = capsys.readouterr()
    assert code == 3
    assert out == ""
    assert err == REVIEW_USAGE


@pytest.mark.parametrize("verb", ["report", "review"])
def test_no_database(verb, tmp_path, capsys, monkeypatch):
    fp_config = _fp_config()
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "factpull.toml").write_text(fp_config.default_config_text(), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    config = fp_config.load_config(str(ws))
    db_path = field(field(config, "output"), "duckdb_path")
    assert not os.path.exists(db_path)

    code = report_task.main([verb, "--workspace", str(ws)], repo_root=_repo_root(),
                            now="2026-12-27T12:00:00Z")
    out, err = capsys.readouterr()
    assert code == 1
    assert out == ""
    assert err == "factpull: no database at " + db_path + "; run factpull build first\n"


@pytest.mark.parametrize("verb", ["report", "review"])
def test_no_claims(verb, tmp_path, capsys, monkeypatch):
    duckdb = pytest.importorskip("duckdb")
    fp_config = _fp_config()
    ws = tmp_path / "ws"
    ws.mkdir()
    data = tmp_path / "data"
    data.mkdir()
    db_file = str(data / "only_t.duckdb")
    con = duckdb.connect(db_file)
    try:
        con.execute("CREATE TABLE main.t (x INTEGER)")
    finally:
        con.close()
    (ws / "factpull.toml").write_text(
        "[output]\nduckdb_path = " + json.dumps(db_file) + "\n", encoding="utf-8"
    )
    monkeypatch.chdir(tmp_path)
    config = fp_config.load_config(str(ws))
    db_path = field(field(config, "output"), "duckdb_path")

    code = report_task.main([verb, "--workspace", str(ws)], repo_root=_repo_root(),
                            now="2026-12-27T12:00:00Z")
    out, err = capsys.readouterr()
    assert code == 1
    assert out == ""
    assert err == (
        "factpull: no claims in " + db_path
        + "; build with conversation or document sources first\n"
    )