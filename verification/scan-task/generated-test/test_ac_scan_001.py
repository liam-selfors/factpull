# hotdocs-criterion: sha256:d8959affa277adf6ea4ff623b6ebe3003439e8fb653a59bd2a3ab0e0731565ad
import importlib.util
import os
import sys
from pathlib import Path

import scan_task


def load_module(path, module_name):
    spec = importlib.util.spec_from_file_location(module_name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _tool_root():
    gen = next(p for p in Path(scan_task.__file__).resolve().parents if p.name == "gen")
    return gen.parent


def _load_fp_config(root):
    base = Path(root) / "gen" / "fp-config"
    flat = base / "fp_config.py"
    path = flat if flat.is_file() else base / "fp_config" / "__init__.py"
    existing = sys.modules.get("fp_config")
    if existing is not None and getattr(existing, "__file__", None):
        if os.path.realpath(existing.__file__) == os.path.realpath(str(path)):
            return existing
    return load_module(str(path), "fp_config")


def test_init_creates_workspace_then_refuses_existing(tmp_path, capsys):
    root = str(_tool_root())
    ws = tmp_path / "ws"
    assert not ws.exists()
    ws_str = str(ws)

    rc = scan_task.main(["init", ws_str], repo_root=root)
    captured = capsys.readouterr()

    assert rc == 0
    assert (ws / "factpull.toml").is_file()
    assert (ws / "sources").is_dir()
    expected = "Created " + ws_str + "/factpull.toml"
    assert captured.out.rstrip("\n") == expected

    fp_config = _load_fp_config(root)
    config = fp_config.load_config(ws_str)
    assert config is not None

    rc2 = scan_task.main(["init", ws_str], repo_root=root)
    captured2 = capsys.readouterr()

    assert rc2 == 3
    assert "already exists" in captured2.err