"""ci_pytest_plugin.py: run the generated tests with plain pytest (CI).

Hand-authored repo tool, never run by a gate. hotdocs runs verification/
itself and records provenance against the environment it ran in. This
plugin lets plain pytest run the same tests on any runner: it puts every
component directory under gen/ on sys.path, as the hotdocs runner does,
so `import <component>` works in the tests.

Usage: PYTHONPATH=tools python -m pytest -p ci_pytest_plugin \
           --import-mode=importlib verification
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]


def pytest_configure(config: pytest.Config) -> None:
    for component in sorted((REPO / "gen").iterdir()):
        if component.is_dir() and str(component) not in sys.path:
            sys.path.append(str(component))
