"""Score the actual parameterized SDK and agent checks by architecture scenario."""

import json
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

import pytest


def targets(item):
    params = getattr(getattr(item, "callspec", None), "params", {})
    if "target" in params:
        return [params["target"]]
    if rid := params.get("rid"):
        return [1 if rid in ("R007", "R077") else 2 if rid in ("R023", "R058", "R118") else 3]
    if "diet" in params:
        return [6 if params["diet"] == "jain" else 5 if params["bad"] == "D0010" else 4]
    if "change" in params:
        return [15 if params["change"] == "closure" else 8]
    if "total" in params:
        return [9, 12 if params["total"] == "2001.00" else 11]
    return {
        "test_t07_no_confirmation": [7],
        "test_t10_budget_omission_and_revision": [10],
        "test_t13_t14_isolation": [13, 14],
    }[item.name]


class Results:
    def __init__(self):
        self.assertions = Counter()
        self.rows = {}

    def pytest_collection_modifyitems(self, items):
        for item in items:
            self.rows[item.nodeid] = dict(targets=targets(item), passed=False)

    def pytest_assertion_pass(self, item, lineno, orig, expl):
        self.assertions[item.nodeid] += 1

    def pytest_runtest_logreport(self, report):
        if report.when == "call" or report.failed:
            self.rows[report.nodeid].update(passed=report.passed, ms=round(report.duration * 1000))

    def report(self):
        by_id = {}
        for k in range(1, 16):
            rows = [v for v in self.rows.values() if k in v["targets"]]
            by_id[f"T{k:02}"] = bool(rows) and all(v["passed"] for v in rows)
        return dict(
            revision=subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
            scenarios=by_id,
            passed_assertions=sum(self.assertions.values()),
            tests=self.rows,
        )


if __name__ == "__main__":
    # Cached test bytecode from the ordinary suite lacks the assertion counter.
    with tempfile.TemporaryDirectory() as cache:
        sys.pycache_prefix = cache
        results = Results()
        code = pytest.main(
            [
                "-q",
                "-o",
                "enable_assertion_pass_hook=true",
                "--tb=short",
                "tests/test_mcp_scenarios.py",
                "tests/test_targeted_agent.py",
                "tests/test_agent_mcp.py::test_injected_menus_not_in_events",
            ],
            plugins=[results],
        )
    report = results.report()
    with Path(sys.argv[1]).open("x") as out:
        json.dump(report, out, indent=2)
        out.write("\n")
    print(report["scenarios"], report["passed_assertions"])
    sys.exit(code or int(not all(report["scenarios"].values())))
