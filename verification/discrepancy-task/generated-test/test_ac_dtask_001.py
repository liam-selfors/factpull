# hotdocs-criterion: sha256:946662a4334f52a8d77ccb710b1e5ce3fa0120db1d703c8c57f2cfe8f51a2c6f
import importlib.util
import json
import sys
from pathlib import Path

import pytest

import discrepancy_task


DISCREPANCIES_USAGE = (
    "factpull: usage: factpull discrepancies [--json] [--all] [--kind KIND] [--workspace DIR]\n"
)
RESOLVE_USAGE = (
    "factpull: usage: factpull resolve ID (--value VALUE | --accept | --reopen) "
    "[--note NOTE] [--actor ACTOR] [--workspace DIR]\n"
)


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def field(value, name):
    return value[name] if isinstance(value, dict) else getattr(value, name)


def find_gen():
    candidates = []
    try:
        candidates.extend(
            p for p in Path(discrepancy_task.__file__).resolve().parents if p.name == "gen"
        )
    except Exception:
        pass
    candidates.append(Path.cwd() / "gen")
    for c in candidates:
        if (c / "fp-config").is_dir():
            return c
    return None


def load_fp_config():
    gen = find_gen()
    if gen is None:
        pytest.skip("fp-config not found")
    base = gen / "fp-config"
    path = base / "fp_config.py"
    if not path.is_file():
        path = base / "fp_config" / "__init__.py"
    existing = sys.modules.get("fp_config")
    if existing is not None and getattr(existing, "__file__", None):
        try:
            if Path(existing.__file__).resolve() == path.resolve():
                return existing
        except Exception:
            pass
    return load_module(str(path), "fp_config")


DISCREPANCIES_CASES = [
    ["discrepancies", "--kind"],
    ["discrepancies", "--json", "--json"],
    ["discrepancies", "extra"],
    ["discrepancies", "--bogus"],
]

RESOLVE_CASES = [
    ["resolve"],
    ["resolve", "--accept"],
    ["resolve", "d1"],
    ["resolve", "d1", "--accept", "--reopen"],
    ["resolve", "d1", "--value"],
    ["resolve", "d1", "--accept", "x"],
]


@pytest.mark.parametrize("args", DISCREPANCIES_CASES)
def test_discrepancies_usage_errors(tmp_path, capsys, args):
    e = tmp_path / "e"
    e.mkdir()
    capsys.readouterr()
    code = discrepancy_task.main(list(args) + ["--workspace", str(e)])
    out, err = capsys.readouterr()
    assert code == 3
    assert out == ""
    assert err == DISCREPANCIES_USAGE


@pytest.mark.parametrize("args", RESOLVE_CASES)
def test_resolve_usage_errors(tmp_path, capsys, args):
    e = tmp_path / "e"
    e.mkdir()
    capsys.readouterr()
    code = discrepancy_task.main(list(args) + ["--workspace", str(e)])
    out, err = capsys.readouterr()
    assert code == 3
    assert out == ""
    assert err == RESOLVE_USAGE


def test_no_database(tmp_path, capsys):
    fp_config = load_fp_config()
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "factpull.toml").write_text(fp_config.default_config_text(), encoding="utf-8")
    config = fp_config.load_config(str(ws))
    db_path = field(field(config, "output"), "duckdb_path")
    assert not Path(db_path).exists()
    capsys.readouterr()
    code = discrepancy_task.main(["discrepancies", "--workspace", str(ws)])
    out, err = capsys.readouterr()
    assert code == 1
    assert out == ""
    assert err == "factpull: no database at " + db_path + "; run factpull build first\n"


def test_no_discrepancy_table(tmp_path, capsys):
    duckdb = pytest.importorskip("duckdb")
    ws = tmp_path / "ws"
    ws.mkdir()
    data = tmp_path / "data"
    data.mkdir()
    db_path = str(data / "other.duckdb")
    con = duckdb.connect(db_path)
    try:
        con.execute("CREATE TABLE main.t (x INTEGER)")
    finally:
        con.close()
    (ws / "factpull.toml").write_text(
        "[output]\nduckdb_path = " + json.dumps(db_path) + "\n", encoding="utf-8"
    )
    capsys.readouterr()
    code = discrepancy_task.main(["discrepancies", "--workspace", str(ws)])
    out, err = capsys.readouterr()
    assert code == 1
    assert out == ""
    assert err == (
        "factpull: no discrepancies in "
        + db_path
        + "; build with conversation or document sources first\n"
    )