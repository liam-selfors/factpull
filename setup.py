"""setup.py: ship gen/ in every standard Factpull build.

HAND-AUTHORED BUILD CONFIG, not a spec-driven component. All metadata
lives in pyproject.toml; this file only adds a build_py step.

The components under gen/ are data found by path
(specs/architecture/dependency-loading.md), not importable packages, so
setuptools would leave them out of a wheel. This step copies gen/ to
`factpull/gen/` inside the build, next to the top-level `factpull_entry`
module, so `pip install .`, `pip install git+...` and `python -m build`
all produce a `factpull` command that runs. An editable install
(`pip install -e .`) copies nothing: the entry module finds the
checkout's own gen/ (see tools/factpull_entry.py).

The build fails if gen/factpull-cli is missing, rather than installing a
command that cannot run.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from setuptools import setup
from setuptools.command.build_py import build_py

HERE = Path(__file__).resolve().parent
IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache")


class build_py_with_gen(build_py):
    def run(self) -> None:
        super().run()
        if getattr(self, "editable_mode", False):
            return
        if not (HERE / "gen" / "factpull-cli" / "factpull_cli.py").is_file():
            raise SystemExit(
                "factpull build: gen/factpull-cli/factpull_cli.py is missing, "
                "so the factpull command could not run. Build from a checkout "
                "(or an sdist made from one) whose components are generated."
            )
        dest = Path(self.build_lib) / "factpull" / "gen"
        if dest.exists():
            shutil.rmtree(dest)
        shutil.copytree(HERE / "gen", dest, ignore=IGNORE)


setup(cmdclass={"build_py": build_py_with_gen})
