#!/usr/bin/env python3
"""Decide the semantic version of the next AAAC pipeline release.

Releases are tagged ``aaac-pipeline-vX.Y.Z``. The digit to bump is read from
the commit messages since the previous release tag:

- ``[major]`` anywhere in a commit message: the target **must** re-transfer
  and the receiving procedure itself changed (a new Oxygen base, a renamed or
  removed payload file, a wrapper whose Config block must be re-tuned).
- ``[minor]``: worth re-transferring - new behaviour or changed rendering
  (a GramFrame upgrade, a template CSS/XSLT change, a new pipeline feature).
- neither: patch. Cosmetic or internal; the target can stay as it is.

``[major]`` wins if both appear; matching is case-insensitive. Every commit
since the last tag is scanned, not only the pushed ones, so a marker in a
commit whose own release run failed is still honoured next time. A PR title
carries the marker for both merge strategies (a merge commit's body holds the
PR title; a squash commit's subject is the PR title).

The first release is 1.0.0: the pipeline is complete and in service, and the
calendar-tagged releases before it (``v2026.11.27-86`` and so on) are left as
they are - a published tag is a record.

Prints shell-style ``KEY=VALUE`` lines the workflow appends to
``$GITHUB_ENV``::

    VERSION=1.0.0
    TAG=aaac-pipeline-v1.0.0
    PREV_TAG=
    BUMP=initial

Dev-host / CI tool only: never shipped to, or run on, the air-gapped target.
"""
from __future__ import annotations

import re
import subprocess
import sys

TAG_PREFIX = "aaac-pipeline-v"
FIRST_VERSION = "1.0.0"

_SEMVER = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")


def latest_version(tags):
    """The highest ``X.Y.Z`` among tags carrying TAG_PREFIX, or None."""
    versions = []
    for tag in tags:
        if not tag.startswith(TAG_PREFIX):
            continue
        match = _SEMVER.match(tag[len(TAG_PREFIX):])
        if match:
            versions.append(tuple(int(part) for part in match.groups()))
    if not versions:
        return None
    return ".".join(str(part) for part in max(versions))


def bump_for(log_text):
    """``major``, ``minor`` or ``patch``, from the markers in the commit log."""
    lowered = log_text.lower()
    if "[major]" in lowered:
        return "major"
    if "[minor]" in lowered:
        return "minor"
    return "patch"


def next_version(previous, log_text):
    """Return ``(version, bump)`` for the release after ``previous``."""
    if previous is None:
        return FIRST_VERSION, "initial"
    major, minor, patch = (int(part) for part in previous.split("."))
    bump = bump_for(log_text)
    if bump == "major":
        return f"{major + 1}.0.0", bump
    if bump == "minor":
        return f"{major}.{minor + 1}.0", bump
    return f"{major}.{minor}.{patch + 1}", bump


def _git(*args):
    return subprocess.run(("git",) + args, check=True, capture_output=True,
                          text=True).stdout


def main():
    previous = latest_version(_git("tag", "--list", TAG_PREFIX + "*").split())
    prev_tag = f"{TAG_PREFIX}{previous}" if previous else ""
    log_text = _git("log", "--format=%B", f"{prev_tag}..HEAD") if prev_tag else ""
    version, bump = next_version(previous, log_text)
    tag = TAG_PREFIX + version
    if _git("tag", "--list", tag).strip():
        print(f"tag {tag} already exists; refusing to overwrite a published "
              "release", file=sys.stderr)
        return 1
    print(f"VERSION={version}")
    print(f"TAG={tag}")
    print(f"PREV_TAG={prev_tag}")
    print(f"BUMP={bump}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
