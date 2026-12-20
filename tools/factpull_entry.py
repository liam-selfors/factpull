#!/usr/bin/env python3
"""factpull_entry.py: the console entry point behind the `factpull` command.

HAND-AUTHORED REPO TOOL, not a spec-driven component (hotdocs
SPEC_GUIDELINES.md section 1, `tools/`). It finds the `factpull-cli`
component under a `gen/` directory, loads it by path, and hands it argv
together with the tool root every component loads its dependencies from
(specs/architecture/dependency-loading.md).

Two layouts are supported:
- a checkout installed with `pip install -e .`: this file is
  `<repo>/tools/factpull_entry.py` and the components are `<repo>/gen/`;
- any standard build (`pip install .`, `pip install factpull`,
  `python -m build`): this file is `<site-packages>/factpull_entry.py`
  and setup.py has copied the components to `<site-packages>/factpull/gen/`.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

_HERE = Path(__file__).resolve().parent


def _tool_root() -> Path | None:
    for candidate in (_HERE / "factpull", _HERE, _HERE.parent):
        if (candidate / "gen" / "factpull-cli" / "factpull_cli.py").is_file():
            return candidate
    return None


def main(argv: list[str] | None = None) -> int:
    root = _tool_root()
    if root is None:
        print(
            "factpull: the factpull-cli component is missing from this installation "
            f"(looked for gen/factpull-cli next to {_HERE}). Reinstall factpull from "
            "PyPI or from a checkout whose components are generated.",
            file=sys.stderr,
        )
        return 3
    path = root / "gen" / "factpull-cli" / "factpull_cli.py"
    spec = importlib.util.spec_from_file_location("factpull_cli", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["factpull_cli"] = module
    spec.loader.exec_module(module)
    args = sys.argv[1:] if argv is None else argv
    return int(module.main(args, tool_root=str(root)) or 0)


if __name__ == "__main__":
    sys.exit(main())
