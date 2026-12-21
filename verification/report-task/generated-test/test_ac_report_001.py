# hotdocs-criterion: sha256:b32376d048066003d18c28b6d3a7b32a835e8184394a00eeecab29118d4e8272
import importlib.util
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


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def gen_dir():
    return next(
        p for p in Path(report_task.__file__).resolve().parents if p.name == "gen"
    )


def repo_root():
    return str(gen_dir().parent)


def load_fp_config():
    base = gen_dir() / "fp-config"
    flat = base / "fp_config.py"
    path = flat if flat.is_file() else base / "fp_config" / "__init__.py"
    existing = sys.modules.get("fp_config")
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "fp_config")


@pytest.mark.parametrize("argv", REPORT_BAD)
def test_report_usage_errors(argv, tmp_path, capsys):
    e = tmp_path / "e"
    e.mkdir()
    capsys.readouterr()
    rc = report_task.main(argv + ["--workspace", str(e)], repo_root=repo_root())
    out, err = capsys.readouterr()
    assert rc == 3
    assert out == ""
    assert err == REPORT_USAGE


@pytest.mark.parametrize("argv", REVIEW_BAD)
def test_review_usage_errors(argv, tmp_path, capsys):
    e = tmp_path / "e"
    e.mkdir()
    capsys.readouterr()
    rc = report_task.main(argv + ["--workspace", str(e)], repo_root=repo_root())
    out, err = capsys.readouterr()
    assert rc == 3
    assert out == ""
    assert err == REVIEW_USAGE


@pytest.mark.parametrize("verb", ["report", "review"])
def test_no_database(verb, tmp_path, capsys):
    fp_config = load_fp_config()
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "factpull.toml").write_text(fp_config.default_config_text(), encoding="utf-8")
    config = fp_config.load_config(str(ws))
    db_path = field(field(config, "output"), "duckdb_path")
    assert not os.path.exists(db_path)

    capsys.readouterr()
    rc = report_task.main([verb, "--workspace", str(ws)], repo_root=repo_root())
    out, err = capsys.readouterr()
    assert rc == 1
    assert out == ""
    assert err == "factpull: no database at " + db_path + "; run factpull build first\n"


@pytest.mark.parametrize("verb", ["report", "review"])
def test_database_without_claim_tables(verb, tmp_path, capsys):
    import duckdb

    fp_config = load_fp_config()
    ws = tmp_path / "ws"
    ws.mkdir()
    db_file = os.path.join(os.path.abspath(str(tmp_path)), "other.duckdb")
    con = duckdb.connect(db_file)
    try:
        con.execute("CREATE TABLE main.t (x INTEGER)")
    finally:
        con.close()

    toml_text = "[output]\n" + "duckdb_path = " + repr(db_file) + "\n"
    (ws / "factpull.toml").write_text(toml_text, encoding="utf-8")
    config = fp_config.load_config(str(ws))
    db_path = field(field(config, "output"), "duckdb_path")
    assert db_path == db_file

    capsys.readouterr()
    rc = report_task.main([verb, "--workspace", str(ws)], repo_root=repo_root())
    out, err = capsys.readouterr()
    assert rc == 1
    assert out == ""
    assert err == (
        "factpull: no claims in "
        + db_path
        + "; build with conversation or document sources first\n"
    )