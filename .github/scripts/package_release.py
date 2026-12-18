#!/usr/bin/env python3
"""Build the deterministic air-gap deliverable zip for a GitHub release.

The archive carries what the air-gapped target needs to publish its DITA in
Oxygen, and nothing else: ``theme/`` (the ``pptx-transform`` publishing
template, its per-concern design notes under ``docs/``, and ``glc-client/``,
the .glc handler's per-PC install files),
``static/`` (the common Welcome / Security pages) and ``README.md``. The
operator extracts it over ``ROOT\\`` on the target.

No Python ships. The PPTX -> DITA generation pipeline was retired (git tag
``generator-final``); the target edits and publishes its own DITA, so a
release never touches it. ``theme/*.py`` (the dev-host ``sync.py``) is
skipped likewise.

Determinism: entries are sorted, every zip timestamp comes from
``--timestamp`` (CI passes the commit date), and the permission/platform
fields are pinned — re-packaging the same commit yields a byte-identical
archive.

Version stamp: ``theme/pptx-transform/resources/template-version.txt`` is
committed as an ``(unreleased)`` placeholder. Given ``--version``, the
archive carries a stamped copy instead, naming the version, tag and source
commit; the working tree is never written. Oxygen copies the template's
``resources/`` into every published output, so the stamp lands at
``oxygen-webhelp/template/resources/template-version.txt`` and the release a
publication was built with can be read off the publication itself. The stamp
carries no packaging time, so a re-package of the same commit is still
byte-identical.

Dev-host / CI tool only: this script never runs on the air-gapped target.
"""

from __future__ import annotations

import argparse
import sys
import time
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]

# Loose files copied to the archive root (target ROOT\).
ROOT_FILES = ("README.md",)

# The committed placeholder the release stamps (archive name = repo path).
VERSION_STAMP = "theme/pptx-transform/resources/template-version.txt"

# 1980-01-01, the zip format's epoch: the stamp used when no commit date is
# supplied, and the earliest one the format can store.
ZIP_EPOCH = 315532800


def collect_entries():
    """Return (source path, archive name) pairs sorted by archive name."""
    entries = []
    for name in ROOT_FILES:
        path = REPO_ROOT / name
        if path.is_file():
            entries.append((path, name))
        else:
            print(f"WARNING: expected root file missing: {name}", file=sys.stderr)
    static_root = REPO_ROOT / "static"
    if static_root.is_dir():
        for path in static_root.rglob("*"):
            if path.is_file():
                entries.append((path, path.relative_to(REPO_ROOT).as_posix()))
    else:
        print("WARNING: static/ missing; archive carries no common pages", file=sys.stderr)
    # theme/ carries the Oxygen publishing template the operator publishes
    # with (GramFrame bundle, dark mode, marking, ...) and the .glc handler.
    # Unlike scripts/vendor/ (dev/CI-only), these must reach the air-gapped box.
    theme_root = REPO_ROOT / "theme"
    if theme_root.is_dir():
        for path in theme_root.rglob("*"):
            # theme/*.py is dev-host tooling for the design loop (sync.py),
            # not something the operator installs.
            if path.is_file() and not (path.parent == theme_root
                                       and path.suffix == ".py"):
                entries.append((path, path.relative_to(REPO_ROOT).as_posix()))
    else:
        print("WARNING: theme/ missing; archive carries no Oxygen template", file=sys.stderr)
    return sorted(entries, key=lambda entry: entry[1])


def stamp_text(version, tag, commit):
    """The release's version stamp, as it ships in the archive."""
    return (
        "AAAC pipeline - pptx-transform publishing template\n"
        "==================================================\n"
        "\n"
        f"Version:        {version}\n"
        f"Tag:            {tag}\n"
        f"Source commit:  {commit}\n"
        "\n"
        "Oxygen copies this file into every published output, at\n"
        "  oxygen-webhelp/template/resources/template-version.txt\n"
        "so the release a publication was built with can be read off the\n"
        "published output itself. The same version names the whole release\n"
        "(template, .glc handler and static pages) it came in.\n"
        "\n"
        "Record the version above in the transfer record. See README.md,\n"
        "\"Getting template updates onto the target\".\n"
    )


def build_zip(out_path, timestamp=ZIP_EPOCH, version=None, tag=None, commit=None):
    """Write the archive and return the (path, arcname) entries packed.

    With ``version``, the template's version stamp is replaced in the archive
    by :func:`stamp_text`; without it the committed placeholder ships as is.
    """
    date_time = time.gmtime(timestamp)[:6]
    entries = collect_entries()
    if not any(arcname == VERSION_STAMP for _, arcname in entries):
        # Deleting the placeholder would silently produce publishes with no
        # version marker at all, the one thing the file exists to prevent.
        raise SystemExit(f"missing {VERSION_STAMP}: it must be committed")
    stamp = None
    if version:
        stamp = stamp_text(version, tag or version, commit or "(unknown)").encode("utf-8")
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out_path, "w") as archive:
        for path, arcname in entries:
            info = zipfile.ZipInfo(arcname, date_time=date_time)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3            # pin "unix" whatever the build host
            info.external_attr = 0o644 << 16  # rw-r--r-- regular file
            data = stamp if stamp is not None and arcname == VERSION_STAMP \
                else path.read_bytes()
            archive.writestr(info, data)
    return entries


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", required=True, help="path of the zip to write")
    parser.add_argument(
        "--timestamp",
        type=int,
        default=ZIP_EPOCH,
        help="unix time stamped on every archive entry (CI passes the commit date)",
    )
    parser.add_argument("--version", help="release version to stamp (e.g. 1.0.0)")
    parser.add_argument("--tag", help="release tag named in the stamp")
    parser.add_argument("--commit", help="source commit named in the stamp")
    args = parser.parse_args(argv)
    entries = build_zip(Path(args.out), args.timestamp,
                        version=args.version, tag=args.tag, commit=args.commit)
    for _, arcname in entries:
        print(arcname)
    print(f"wrote {args.out} ({len(entries)} files)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
