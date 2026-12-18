"""The semantic-version decision for AAAC pipeline releases.

Guards .github/scripts/release_version.py: the first release is 1.0.0, the
calendar-tagged releases before it are ignored, patch is the default and the
[minor]/[major] markers bump their digit.
"""
from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / ".github" / "scripts" / "release_version.py"


def _load():
    spec = importlib.util.spec_from_file_location("release_version", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@unittest.skipUnless(SCRIPT.is_file(), "release_version.py not present in this tree")
class ReleaseVersionTests(unittest.TestCase):
    def setUp(self):
        self.rv = _load()

    def test_first_release_is_1_0_0(self):
        self.assertEqual(self.rv.next_version(None, "[major] anything"),
                         ("1.0.0", "initial"))

    def test_calendar_tags_are_not_versions(self):
        tags = ["v2026.11.27-86", "v2026.11.20-85", "gramframe-v0.3.2"]
        self.assertIsNone(self.rv.latest_version(tags))

    def test_latest_is_numeric_not_lexical(self):
        tags = ["aaac-pipeline-v1.9.0", "aaac-pipeline-v1.10.0",
                "aaac-pipeline-v1.2.3", "v2026.11.27-86"]
        self.assertEqual(self.rv.latest_version(tags), "1.10.0")

    def test_malformed_semver_tags_are_ignored(self):
        tags = ["aaac-pipeline-v1.0", "aaac-pipeline-v1.0.0-rc1",
                "aaac-pipeline-v1.0.0"]
        self.assertEqual(self.rv.latest_version(tags), "1.0.0")

    def test_patch_is_the_default(self):
        self.assertEqual(self.rv.next_version("1.2.3", "Fix a typo\n"),
                         ("1.2.4", "patch"))

    def test_minor_marker(self):
        self.assertEqual(
            self.rv.next_version("1.2.3", "Upgrade GramFrame [Minor]\n"),
            ("1.3.0", "minor"))

    def test_major_wins_over_minor(self):
        log = "[minor] one change\n\nMerge PR\n\n[MAJOR] another\n"
        self.assertEqual(self.rv.next_version("1.2.3", log), ("2.0.0", "major"))


if __name__ == "__main__":
    unittest.main()
