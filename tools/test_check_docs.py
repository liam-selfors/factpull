"""Tests for tools/check_docs.py, standard library only.

    python -m unittest tools/test_check_docs.py
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
_spec = importlib.util.spec_from_file_location("check_docs", HERE / "check_docs.py")
check_docs = importlib.util.module_from_spec(_spec)
sys.modules["check_docs"] = check_docs
_spec.loader.exec_module(check_docs)


def git(root, *args):
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True,
                   env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
                        "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"})


class Repo:
    """A throwaway git repository."""

    def __init__(self, files=None, settings=""):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        git(self.root, "init", "-q", "-b", "main")
        self.write({"tools/check_docs.toml": settings, **(files or {})})
        self.commit("base")
        git(self.root, "branch", "base")

    def write(self, files):
        for name, text in files.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(textwrap.dedent(text), encoding="utf-8")

    def commit(self, message):
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "--allow-empty", "-m", message)

    def check(self):
        return check_docs.run_checks(self.root, check_docs.load_settings(self.root))

    def pr(self, body="", head_ref="feature", title="Change"):
        return check_docs.check_pr(self.root, check_docs.load_settings(self.root), "base", body, head_ref, title)

    def close(self):
        self._tmp.cleanup()


PR_SETTINGS = """
[pr]
visible = ["specs/product/**", "data/models/**", "tools/*.py"]
not_visible = ["tools/test_*.py"]
docs = ["README.md", "**/README.md", "docs/**"]
dependency_files = ["pyproject.toml", "*.lock"]
placeholder = "<reason>"
"""


class LinkTests(unittest.TestCase):
    def setUp(self):
        self.repo = Repo({
            "README.md": """
                # Title

                ## Getting started

                See [the guide](docs/guide.md#install-it), [setup](#getting-started),
                [a folder](docs/) and [the web](https://example.com/x).

                ```
                [not a link](nowhere.md)
                ```

                `[also not](nowhere.md)`
                """,
            "docs/guide.md": """
                # Guide

                ## Install it

                <a id="custom"></a>
                Back to [the readme](../README.md) and [custom](#custom).
                """,
            "notes/scratch.md": "[broken](missing.md)\n",
        })

    def tearDown(self):
        self.repo.close()

    def test_good_links_pass_and_notes_are_left_out(self):
        self.assertEqual(self.repo.check(), [])

    def test_a_missing_file_fails(self):
        self.repo.write({"docs/extra.md": "See [it](gone.md).\n"})
        self.repo.commit("extra")
        problems = self.repo.check()
        self.assertEqual(len(problems), 1)
        self.assertIn("docs/extra.md:1: gone.md does not exist", problems[0])

    def test_a_missing_anchor_fails(self):
        self.repo.write({"docs/extra.md": "See [it](guide.md#nope) and [ok](guide.md#install-it).\n"})
        self.repo.commit("extra")
        problems = self.repo.check()
        self.assertEqual(len(problems), 1)
        self.assertIn("#nope", problems[0])

    def test_an_untracked_file_is_not_read(self):
        (self.repo.root / "loose.md").write_text("[x](gone.md)\n")
        self.assertEqual(self.repo.check(), [])

    def test_pypi_readme_needs_full_links(self):
        self.repo.write({"tools/check_docs.toml": '[links]\npypi_readmes = ["README.md"]\n'})
        self.repo.commit("pypi")
        problems = self.repo.check()
        self.assertTrue(problems)
        self.assertTrue(all("PyPI" in p for p in problems))
        self.assertFalse(any("#getting-started" in p for p in problems))

    def test_slugs(self):
        self.assertEqual(check_docs.slug("Install `dmt` (0.1)!"), "install-dmt-01")
        self.assertEqual(check_docs.slug("What we chose"), "what-we-chose")
        self.assertEqual(
            check_docs.anchors("# A\n## A\n## A\n"), {"a", "a-1", "a-2"})


class CommandTests(unittest.TestCase):
    def setUp(self):
        prog = textwrap.dedent('''
            import argparse, sys
            p = argparse.ArgumentParser(prog="tool")
            sub = p.add_subparsers(dest="cmd")
            sub.add_parser("build")
            up = sub.add_parser("upstream")
            upsub = up.add_subparsers(dest="u")
            upsub.add_parser("sync")
            upsub.add_parser("status")
            sub.add_parser("lint")
            p.parse_args()
            ''')
        self.repo = Repo({"prog.py": prog})
        self.settings = (
            '[[commands]]\nprogram = "tool"\n'
            f'help = ["{sys.executable}", "prog.py"]\n'
        )

    def tearDown(self):
        self.repo.close()

    def _readme(self, text):
        self.repo.write({"README.md": text, "tools/check_docs.toml": self.settings})
        self.repo.commit("readme")
        return check_docs.check_commands(self.repo.root, check_docs.load_settings(self.repo.root))

    def test_commands_are_read_from_the_program(self):
        found = check_docs.program_commands([sys.executable, "prog.py"], cwd=self.repo.root)
        self.assertIn(("upstream", "sync"), found)
        self.assertIn(("lint",), found)

    def test_a_listed_help_and_option_values_are_understood(self):
        self.repo.write({"verbs.py": textwrap.dedent('''
            import sys
            if sys.argv[1:] == ["--help"]:
                print("tool 1.0\\nusage: tool <verb words> [args...]\\n  lint             check things\\n  upstream sync    sync upstream\\n\\nMore text.")
            else:
                print("usage: tool x [--format {text,json}]")
            ''')})
        found = check_docs.program_commands([sys.executable, "verbs.py"], cwd=self.repo.root)
        self.assertEqual(found, [("lint",), ("upstream", "sync")])

    def test_every_command_listed_passes(self):
        problems = self._readme(
            "Run `tool build`, `tool lint`, `tool upstream sync` and `tool upstream status`.\n")
        self.assertEqual(problems, [])

    def test_a_missing_command_fails(self):
        problems = self._readme("Run `tool build` and `tool upstream sync`.\n")
        joined = "\n".join(problems)
        self.assertIn("`tool lint` is a command", joined)
        self.assertIn("`tool upstream status` is a command", joined)

    def test_a_command_that_does_not_exist_fails(self):
        problems = self._readme(
            "```\ntool build\ntool lint\ntool upstream sync\ntool upstream status\ntool publish\n```\n")
        self.assertEqual(len(problems), 1)
        self.assertIn("`tool publish` names a command that doesn't exist", problems[0])


class ComponentTests(unittest.TestCase):
    def setUp(self):
        self.repo = Repo({
            "specs/components/alpha/component.md": "x\n",
            "specs/components/beta/component.md": "x\n",
            "gen/alpha/alpha.py": "",
            "gen/beta/beta.py": "",
            "specs/architecture/decomposition.md": "| Component | Does |\n| --- | --- |\n| `comp-alpha` | a |\n| `beta` | b |\n",
            "tools/check_docs.toml": '[decomposition]\ntable = "specs/architecture/decomposition.md"\n',
        })

    def tearDown(self):
        self.repo.close()

    def test_a_complete_table_passes(self):
        self.assertEqual(check_docs.check_components(self.repo.root, check_docs.load_settings(self.repo.root)), [])

    def test_a_missing_component_and_an_unbuilt_one_fail(self):
        self.repo.write({
            "specs/components/gamma/component.md": "x\n",
            "specs/components/delta/component.md": "x\n",
            "specs/architecture/decomposition.md": "| Component | Does |\n| --- | --- |\n| `alpha` | a |\n| `beta` | b |\n| `delta` | d |\n",
        })
        problems = check_docs.check_components(self.repo.root, check_docs.load_settings(self.repo.root))
        joined = "\n".join(problems)
        self.assertIn("gamma is missing from the table", joined)
        self.assertIn("lists delta, which is not built", joined)


class PlannedComponentTests(unittest.TestCase):
    def setUp(self):
        self.repo = Repo({
            "specs/components/alpha/component.md": "x\n",
            "gen/alpha/alpha.py": "",
            "specs/architecture/decomposition.md": (
                "## Built\n\n| Component | Does |\n| --- | --- |\n| `alpha` | a |\n\n"
                "## Planned, not built\n\n| Component | Does |\n| --- | --- |\n| `beta` | b |\n| `gamma` | c |\n"),
            "specs/components/gamma/component.md": "x\n",
            "tools/check_docs.toml": '[decomposition]\ntable = "specs/architecture/decomposition.md"\nplanned_headings = ["Planned, not built"]\n',
        })

    def tearDown(self):
        self.repo.close()

    def _problems(self):
        return check_docs.check_components(self.repo.root, check_docs.load_settings(self.repo.root))

    def test_planned_rows_are_not_missing(self):
        self.assertEqual(self._problems(), [])

    def test_a_planned_component_that_is_built_must_move(self):
        self.repo.write({"gen/beta/beta.py": ""})
        problems = self._problems()
        self.assertEqual(len(problems), 1)
        self.assertIn("beta is listed as planned but is built", problems[0])

    def test_without_the_setting_planned_rows_count_as_built_ones(self):
        self.repo.write({"tools/check_docs.toml": '[decomposition]\ntable = "specs/architecture/decomposition.md"\n'})
        joined = "\n".join(self._problems())
        self.assertIn("lists beta, which has no specs/components/beta/component.md", joined)
        self.assertIn("lists gamma, which is not built", joined)


class PullRequestTests(unittest.TestCase):
    def setUp(self):
        self.repo = Repo({
            "README.md": "# Readme\n",
            "specs/product/x.md": "x\n",
            "pyproject.toml": '[project]\nname = "x"\ndependencies = ["a>=1"]\n\n[project.optional-dependencies]\ndev = ["b"]\n',
        }, settings=PR_SETTINGS)
        git(self.repo.root, "checkout", "-q", "-b", "feature")

    def tearDown(self):
        self.repo.close()

    def _change(self, files):
        self.repo.write(files)
        self.repo.commit("change")

    def test_a_visible_change_without_docs_fails_and_says_why(self):
        self._change({"specs/product/x.md": "changed\n"})
        problems = self.repo.pr("Some text.")
        self.assertEqual(len(problems), 1)
        self.assertIn("specs/product/x.md", problems[0])
        self.assertIn("Docs: not needed because", problems[0])

    def test_a_visible_change_with_docs_passes(self):
        self._change({"specs/product/x.md": "changed\n", "README.md": "# Readme\nMore.\n"})
        self.assertEqual(self.repo.pr(""), [])

    def test_a_real_reason_passes(self):
        self._change({"specs/product/x.md": "changed\n"})
        body = "## Docs\nDocs: not needed because the wording of a spec changed, not what it does.\n"
        self.assertEqual(self.repo.pr(body), [])

    def test_placeholder_and_empty_reasons_fail(self):
        self._change({"specs/product/x.md": "changed\n"})
        for body in ("Docs: not needed because <reason>", "Docs: not needed because",
                     "Docs: not needed because ...", "Docs: not needed because n/a",
                     "Docs: not needed because trivial"):
            with self.subTest(body=body):
                self.assertEqual(len(self.repo.pr(body)), 1)

    def test_a_hostile_description_is_only_text(self):
        self._change({"specs/product/x.md": "changed\n"})
        marker = self.repo.root / "pwned"
        body = (f"$(touch {marker}) `touch {marker}` \"; touch {marker}; echo \" ' ${{x}} \\\n"
                f"Docs: not needed because $(touch {marker}) is only text here, `really`.\n")
        event = self.repo.root.parent / (self.repo.root.name + "-event.json")
        event.write_text(json.dumps({"pull_request": {"body": body, "head": {"ref": "feature"}, "title": "x"}}))
        try:
            code = check_docs.main(["--root", str(self.repo.root), "--pr", "base", "--event", str(event)])
        finally:
            event.unlink()
        self.assertEqual(code, 0)
        self.assertFalse(marker.exists())

    def test_invisible_changes_pass(self):
        self._change({"tools/test_x.py": "x\n", "other.txt": "x\n"})
        self.assertEqual(self.repo.pr(""), [])

    def test_a_changelog_line_alone_is_not_docs(self):
        self._change({"specs/product/x.md": "changed\n", "CHANGELOG.md": "- Changed x.\n"})
        problems = self.repo.pr("")
        self.assertEqual(len(problems), 1)
        self.assertIn("CHANGELOG line alone", problems[0])

    def test_a_release_passes_whatever_its_name(self):
        self._change({"pyproject.toml": '[project]\nname = "x"\nversion = "0.2"\ndependencies = ["a>=1"]\n\n[project.optional-dependencies]\ndev = ["b"]\n',
                      "CHANGELOG.md": "## 0.2\n- Things.\n"})
        self.assertEqual(self.repo.pr("", head_ref="release/0.2", title="Release 0.2"), [])

    def test_a_title_or_branch_never_turns_the_check_off(self):
        self._change({"specs/product/x.md": "changed\n"})
        self.assertEqual(len(self.repo.pr("", head_ref="release/0.2", title="Release 0.2")), 1)
        self.assertEqual(len(self.repo.pr("", head_ref="dependabot/pip/a-2", title="Bump a")), 1)

    def test_missing_settings_are_an_error(self):
        (self.repo.root / "tools" / "check_docs.toml").unlink()
        self.assertEqual(check_docs.main(["--root", str(self.repo.root)]), 2)
        self.repo.write({"tools/check_docs.toml": "[pr]\nvisible = []\ndocs = [\"README.md\"]\n"})
        self._change({"specs/product/x.md": "changed\n"})
        self.assertEqual(check_docs.main(["--root", str(self.repo.root), "--pr", "base", "--body-file", os.devnull]), 2)

    def test_a_dependency_only_change_passes_but_new_extras_do_not(self):
        self._change({"pyproject.toml": '[project]\nname = "x"\ndependencies = ["a>=2"]\n\n[project.optional-dependencies]\ndev = ["b>=2"]\n'})
        self.assertEqual(self.repo.pr(""), [])
        self._change({"pyproject.toml": '[project]\nname = "x"\ndependencies = ["a>=2"]\n\n[project.optional-dependencies]\ndev = ["b>=2"]\nserve = ["c"]\n'})
        problems = self.repo.pr("")
        self.assertEqual(len(problems), 1)
        self.assertIn("extras", problems[0])

    def test_body_file_and_exit_codes(self):
        self._change({"specs/product/x.md": "changed\n"})
        body = self.repo.root.parent / (self.repo.root.name + "-body.md")
        body.write_text("nothing here\n")
        try:
            self.assertEqual(check_docs.main(["--root", str(self.repo.root), "--pr", "base", "--body-file", str(body)]), 1)
            self.assertEqual(check_docs.main(["--root", str(self.repo.root), "--pr", "no-such-base", "--body-file", str(body)]), 2)
        finally:
            body.unlink()


if __name__ == "__main__":
    unittest.main()
