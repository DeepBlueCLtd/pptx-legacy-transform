"""Structural checks on the Python that remains after the generator's retirement.

The PPTX -> DITA generation pipeline was retired (tag ``generator-final``);
the DITA tree is now committed under ``dita/``. What Python remains is
dev-host / CI tooling around publishing (``scripts/publish_html.py``,
``theme/sync.py``, ``.github/scripts/``) and none of it ships to the
air-gapped target. It and the test suite stay standard-library only, so a
bare Python 3.9+ runs them with no install step.
"""

from __future__ import annotations

import ast
import os
import sys
import time
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

STDLIB_NAMES: set[str] = set(sys.stdlib_module_names) | {"__future__"}

# In-tree modules the tests import by name.
IN_TREE: set[str] = {"publish_html", "tests"}


def _iter_test_cases(suite: unittest.TestSuite):
    """Recursively yield every TestCase under ``suite``."""
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from _iter_test_cases(item)
        else:
            yield item


def _imported_top_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                names.add(alias.name.split(".", 1)[0])
        elif isinstance(node, ast.ImportFrom):
            if node.module and node.level == 0:
                names.add(node.module.split(".", 1)[0])
    return names


class AirGappedReadinessTests(unittest.TestCase):

    def test_python_is_stdlib_only(self) -> None:
        targets = list((REPO_ROOT / "scripts").glob("*.py"))
        targets.append(REPO_ROOT / "theme" / "sync.py")
        targets.extend((REPO_ROOT / ".github" / "scripts").glob("*.py"))
        targets.extend((REPO_ROOT / "tests").glob("test_*.py"))
        offenders = [
            (path.name, mod)
            for path in targets
            for mod in sorted(_imported_top_modules(path))
            if mod not in STDLIB_NAMES and mod not in IN_TREE
        ]
        self.assertEqual(offenders, [], f"unexpected third-party imports: {offenders}")

    def test_no_generation_pipeline_left_in_main(self) -> None:
        """The retired generator must not creep back in piecemeal: its
        canonical scripts, root wrappers and input corpus live only at the
        ``generator-final`` tag."""
        retired = [
            "scripts/generate_dita.py", "scripts/extract_to_csv.py",
            "scripts/deduplicate_csv.py", "source", "pipeline.py",
            "requirements.txt",
        ]
        present = [p for p in retired if (REPO_ROOT / p).exists()]
        self.assertEqual(present, [], f"retired pipeline files present: {present}")

    def test_test_suite_runs_under_one_minute(self) -> None:
        loader = unittest.TestLoader()
        suite = loader.discover(start_dir=str(REPO_ROOT / "tests"), pattern="test_*.py")
        filtered = unittest.TestSuite()
        for case in _iter_test_cases(suite):
            if case.id().split(".")[0] != "test_air_gapped_readiness":
                filtered.addTest(case)
        with open(os.devnull, "w") as devnull:
            runner = unittest.TextTestRunner(verbosity=0, stream=devnull)
            start = time.perf_counter()
            runner.run(filtered)
            elapsed = time.perf_counter() - start
        self.assertLess(elapsed, 60.0, f"suite took {elapsed:.2f}s; budget is 60s")


if __name__ == "__main__":
    unittest.main()
