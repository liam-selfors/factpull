"""Run the ``dmt`` command in an output project and parse what it prints."""

import os
import re
import subprocess
from dataclasses import dataclass


class DmtNotFound(Exception):
    """Raised when the dmt command cannot be started."""


@dataclass(eq=True)
class Diagnostic:
    path: str | None
    line: int | None
    severity: str
    code: str
    message: str


@dataclass(eq=True)
class TestSummary:
    passed: int
    failed: int
    errored: int
    failed_tests: list
    errored_tests: list


@dataclass(eq=True)
class DmtResult:
    args: list
    exit_code: int
    ok: bool
    timed_out: bool
    stdout: str
    stderr: str
    diagnostics: list
    tests: TestSummary | None


_DIAGNOSTIC_RE = re.compile(
    r"^(.*?):(\d+|None): (error|warning) (\S+): (.*)$"
)
_SUMMARY_RE = re.compile(r"^Tests: (\d+) passed, (\d+) failed, (\d+) errored$")
_FAIL_RE = re.compile(r"^FAIL (.+?) \(\d+ violating rows\)$")
_ERROR_RE = re.compile(r"^ERROR (.+?): .*$")


def parse_diagnostics(text: str) -> list:
    diagnostics = []
    for raw in text.splitlines():
        m = _DIAGNOSTIC_RE.match(raw)
        if m is None:
            continue
        path, line, severity, code, message = m.groups()
        diagnostics.append(
            Diagnostic(
                path=None if path == "None" else path,
                line=None if line == "None" else int(line),
                severity=severity,
                code=code,
                message=message,
            )
        )
    return diagnostics


def parse_test_summary(text: str):
    counts = None
    failed_tests = []
    errored_tests = []
    for raw in text.splitlines():
        m = _SUMMARY_RE.match(raw)
        if m is not None:
            counts = tuple(int(g) for g in m.groups())
            continue
        m = _FAIL_RE.match(raw)
        if m is not None:
            failed_tests.append(m.group(1))
            continue
        m = _ERROR_RE.match(raw)
        if m is not None:
            errored_tests.append(m.group(1))
    if counts is None:
        return None
    return TestSummary(
        passed=counts[0],
        failed=counts[1],
        errored=counts[2],
        failed_tests=failed_tests,
        errored_tests=errored_tests,
    )


def run_dmt(project_dir: str, args: list, *, dmt_command: str = "dmt",
            env: dict | None = None, timeout: float = 600) -> DmtResult:
    try:
        proc = subprocess.Popen(
            [dmt_command, *args],
            cwd=project_dir,
            env={**os.environ, **(env or {})},
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            encoding="utf-8",
            errors="replace",
        )
    except OSError as exc:
        raise DmtNotFound(f"cannot start {dmt_command}: {exc}") from exc
    timed_out = False
    try:
        stdout, stderr = proc.communicate(timeout=timeout)
        exit_code = proc.returncode
    except subprocess.TimeoutExpired:
        proc.kill()
        stdout, stderr = proc.communicate()
        exit_code = -1
        timed_out = True
    stdout = stdout or ""
    stderr = stderr or ""
    return DmtResult(
        args=list(args),
        exit_code=exit_code,
        ok=exit_code == 0,
        timed_out=timed_out,
        stdout=stdout,
        stderr=stderr,
        diagnostics=parse_diagnostics(stdout + "\n" + stderr),
        tests=parse_test_summary(stdout),
    )


def build(project_dir: str, *, dmt_command: str = "dmt",
          env: dict | None = None) -> list:
    results = []
    for command in ("compile", "plan", "apply", "test"):
        result = run_dmt(project_dir, [command], dmt_command=dmt_command, env=env)
        results.append(result)
        if not result.ok:
            break
    return results
