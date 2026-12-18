"""DITA generator (User Story 1, MVP).

Consumes the signed-off intermediate CSV and writes the DITA topic tree,
ditamaps, and skipped report under ``--out``. This is the
deliverable the migration pipeline exists to produce; everything before
this script feeds it.

Logging convention (R10): dual stdout + ``generate.log`` per-stage file
handlers, three levels (INFO/WARNING/ERROR), no silent exception
swallowing (FR-014). The single helper ``setup_logging`` mirrors the
identical helper in ``extract_to_csv.py`` and ``introspect_pptx.py`` so
the air-gapped maintainer reads one shape of code in every script.

Output is deterministic (sorted iteration, no embedded timestamps,
LF line endings, UTF-8 without BOM) so a second run over the same CSV
produces byte-identical files (R9, FR-013, SC-004).
"""

from __future__ import annotations

import argparse
import csv
import io
import logging
import re
import shutil
import sys
import xml.etree.ElementTree as ET
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


CSV_COLUMNS: tuple[str, ...] = (
    "publication", "chapter", "gram_id", "vessel_name", "topic_type",
    "sequence", "topic_filename", "display_text", "link_href", "glc_path",
    "time_end", "bandwidth", "bandcentre", "png_path", "file_size", "wav_treatment", "warnings",
)

# Optional refactoring-planning columns the extractor now writes. Their
# presence is not required (old CSVs still validate) but when present
# they steer DITA generation per spec 005-style refactor flow.
#
# ``master_png_path`` (feature 006) is read with an empty default and is
# never added to the strict ``CSV_COLUMNS`` required-set, so a CSV without
# it (the current 16-column ``source.csv`` or any legacy CSV) stays valid
# and produces byte-identical output — the deduplication feature is inert
# by default (FR-010, SC-005).
#
# ``analysis_doc_path`` (feature 013) is likewise optional: a CSV written before
# that feature simply has no such cell, which reads as "no Word original
# recorded" and produces exactly the output it did before.
OPTIONAL_CSV_COLUMNS: tuple[str, ...] = (
    "target_doc", "target_chapter", "target_ext", "master_png_path",
    "target_gram_id", "analysis_doc_path",
)

# Stable basename stem for the analysis sheet's editable Word original, copied
# beside the topic under its source extension (feature 013). Mirrors the
# ``analysis.png`` convention so the gram folder is self-describing: the picture
# the page shows and the document it was rendered from, side by side.
ANALYSIS_DOC_STEM = "analysis"

# In-memory-only row annotation: the 1-based line number each row occupied in
# the source CSV (header is line 1, so the first data row is line 2). Stamped
# by ``read_csv`` and read by ``require_field`` so an abort can point the
# operator straight at the offending row in a large CSV. Never a CSV column,
# so it does not round-trip to disk; the double-underscore name keeps it clear
# of any real column.
_SOURCE_LINE = "__source_line__"

# The ``@name`` of the DITA ``<data>`` provenance element that flags a
# redirected (deduplicated) lofar and anchors its reversal (feature 006).
ORIGINAL_ASSET_PATH = "original-asset-path"

# The ``@name`` of the DITA ``<data>`` element that carries a ``.wav``-backed
# gram's audio into the published output (issue #177). The page links the
# ``.glc``; the ``.wav`` is named only *inside* that ``.glc``, which every
# publisher treats as an opaque resource — so without an explicit reference
# from the topic the audio never leaves ``dita/`` and the published GLC link
# resolves to a config file with no audio behind it. ``<data>`` is the
# standard DITA metadata element (DTD-valid with ``@href``/``@format``/
# ``@scope``) and renders as nothing in XHTML/webhelp, so the published pages
# are byte-identical while DITA-OT copies the file it names next to the
# ``.glc``. Unfiltered — the audio must reach every edition.
COMPANION_AUDIO_PATH = "companion-audio"

# XML declaration + OASIS DOCTYPE preambles emitted at the head of every
# generated topic and ditamap. Oxygen identifies a file as DITA by its
# DOCTYPE public ID; without these its DITA Maps Manager rejects a bare
# ``<map>`` ("This file does not appear to be a DITA map") and Author
# will not recognise a bare ``<topic>``. The same constants are mirrored
# in ``publish_html.py`` for DITA-OT's benefit.
TOPIC_DOCTYPE = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<!DOCTYPE topic PUBLIC "-//OASIS//DTD DITA Topic//EN" "topic.dtd">\n'
)
MAP_DOCTYPE = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<!DOCTYPE map PUBLIC "-//OASIS//DTD DITA Map//EN" "map.dtd">\n'
)

# Common static pages (feature 010): topics shared by every publication,
# copied into each publication folder and referenced as the first ditamap
# entries — ahead of the "Grams" nav folder. Welcome leads, Security second;
# any further top-level ``*.dita`` under the static root follow alphabetically.
STATIC_PAGE_ORDER: tuple[str, ...] = ("welcome.dita", "security.dita")

# Navtitle of the <topichead> that demotes the per-gram topicrefs out of the
# ditamap root into a single nav entry (feature 010).
GRAMS_NAVTITLE = "Grams"

# 7 Questions image — shown at the top of student gram pages (the analysis
# sheet is instructor-only so students see this section first) and also
# surfaced as a root-level topic in every publication's ditamap. The in-body
# section is *student-only* (see STUDENT_ONLY_AUDIENCE): instructors get the
# 7 Questions image as the root-level nav topic only, not repeated on every
# gram page. The root-level topic is unfiltered, so both editions keep it.
SEVEN_QUESTIONS_IMAGE = "7_questions.png"
SEVEN_QUESTIONS_TOPIC_STEM = "7_questions"
# NCNames (XML id attributes) cannot start with a digit, so the topic id differs
# from the filename stem.
SEVEN_QUESTIONS_TOPIC_ID = "seven-questions"
SEVEN_QUESTIONS_TOPIC_TITLE = "7 Questions"
# Stable section id so the floating nav panel can link to it in-page.
SEVEN_QUESTIONS_SECTION_ID = "seven-questions"

# Audience token for student-only content — currently just the in-body 7
# Questions section (and its nav-panel jump link). This is the mirror of the
# instructor-only ``-trainee`` convention: the *instructor* DITAVAL excludes
# it, the trainee (student) DITAVAL leaves it in. An element carrying this
# token therefore survives only in the student edition.
STUDENT_ONLY_AUDIENCE = "student-only"

# Hidden, instructor-only per-page edition marker. The trainee DITAVAL strips
# audience="-trainee", so this element survives only in the *instructor* build;
# its outputclass surfaces it as ``<p class="gf-persistent">`` in the rendered
# HTML. The class name is GramFrame's DITA-friendly trainer-context signal
# (v0.1.11+): GramFrame detects ``class="gf-persistent"`` reliably because
# DITA-OT/Oxygen pass @outputclass through to @class without rewriting it
# (unlike @id, which they uniquify per-page). A single shared stylesheet also
# keys the Oxygen WebHelp search box (and the classification banner) off it —
# present means instructor, absent means student — so both transformation
# scenarios can run the *same* publishing template instead of a student-only
# variant whose only job is to hide the (useless) search box. The class name
# only ever appears in instructor output, so it never trips the student "no
# instructor" leakage check (SC-002).
EDITION_MARKER_OUTPUTCLASS = "gf-persistent"

# Topic body-group open tags into which a static page's edition marker is
# inserted (string surgery, so the author's formatting is preserved elsewhere).
_STATIC_BODY_OPEN_RE = re.compile(
    r"<(?:body|conbody|taskbody|refbody|glossbody)\b[^>]*>"
)

LOGGER = logging.getLogger(__name__)

# Optional testing aid: when set via ``--stub-wav``, every .wav copy in
# ``copy_asset`` is sourced from this path instead of the real file.
# Keeps the DITA tree slim for transit during cross-network testing.
_STUB_WAV_PATH: "Path | None" = None

# Temporary debugging aid: when enabled, every gram topic carries a visible
# instructor-only block mapping its published path (``week-N/gram-NN``) back to
# its source publication, source chapter/deck title and original ``gram_id`` —
# so an operator staring at a published page (e.g. a missing analysis image) can
# find the source PPTX it came from. OFF by default; pass ``--debug-provenance``
# to stamp it while tracing a broken page.
_DEBUG_PROVENANCE: bool = False


def _write_text(path: Path, text: str) -> None:
    """Write ``text`` with LF endings, working on Python 3.9.

    ``Path.write_text`` only grew a ``newline`` parameter in 3.10; the
    air-gapped target runs WinPython 3.9, so force LF via ``open`` to
    preserve the byte-identical-output contract.
    """
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def setup_logging(log_path: Path) -> None:
    """Configure dual stdout + per-stage-file logging."""
    root = logging.getLogger()
    for handler in list(root.handlers):
        root.removeHandler(handler)
    formatter = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    stream = logging.StreamHandler(sys.stdout)
    stream.setLevel(logging.INFO)
    stream.setFormatter(formatter)
    file_handler = logging.FileHandler(log_path, mode="w", encoding="utf-8")
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(formatter)
    root.setLevel(logging.DEBUG)
    root.addHandler(stream)
    root.addHandler(file_handler)


# -----------------------------------------------------------------------------
# Trust boundary: fail-fast on our own artifacts (constitution VII)
# -----------------------------------------------------------------------------
#
# Be ruthless with data this pipeline produces and forbids editing; stay
# forgiving only at the boundary with input we do not control (the legacy
# .pptx corpus, the .glc files) and with uncertain *author* judgement (those
# are warned-and-deferred per Principle IV, not crashed). A blank value in one
# of *our* required identity columns, or in a field whose emptiness would
# silently corrupt one of our own invariants, is a defect in our pipeline — so
# we fail loud at the point of use rather than coercing it to "".

class PipelineDataError(Exception):
    """A blank/missing Zone-A required field in an artifact we produced.

    Raised by ``require_field``. Distinct from the warn-and-defer treatment of
    uncertain *source* data (constitution Principle IV): this is our own bug to
    fix, so it aborts the run loudly instead of silently emitting a malformed
    topic. See constitution VII ("Strict on Self-Authored Data").
    """


def require_field(row: dict, field: str, *, line_no: int | None = None) -> str:
    """Return ``row[field]`` stripped, hard-failing if absent or blank.

    For the CSV identity columns (``csv-schema.md`` marks them *Empty allowed?
    = no*: ``publication``, ``gram_id``, ``topic_type``, ``sequence``,
    ``topic_filename``) and for any value promoted to Zone A because an empty
    one would break our own logic (the ``.wav`` dedup view fields). These are
    data our extractor produces and the author must not edit, so a blank one is
    a pipeline defect we fail loud on (constitution VII) — not the messy
    *source* value that ``copy_asset`` dangles or that Principle IV defers.
    """
    value = (row.get(field) or "").strip()
    if value:
        return value
    if line_no is None:
        line_no = row.get(_SOURCE_LINE)
    where = f" at CSV line {line_no}" if line_no is not None else ""
    raise PipelineDataError(
        f"Required field {field!r} is missing or blank{where} "
        f"(publication={row.get('publication', '')!r}, "
        f"gram_id={row.get('gram_id', '')!r}, "
        f"topic_type={row.get('topic_type', '')!r}, "
        f"sequence={row.get('sequence', '')!r}). This is identity data our "
        f"own pipeline produces and must never be empty — fix the offending "
        f"row rather than leaving the cell blank (constitution VII)."
    )


# -----------------------------------------------------------------------------
# CSV reader
# -----------------------------------------------------------------------------

def _normalise_gram_id(raw: str) -> str:
    """Canonicalise a ``gram_id`` cell to a plain integer string.

    The CSV stage doubles as the author's refactoring surface — when
    moving grams between chapters/publications they often need to
    renumber to avoid colliding with grams already in the target.
    Keeping the column as a bare integer (``"5"``, ``"12"``) makes
    that affordance obvious in any spreadsheet editor; the author
    types the new number and moves on.

    Legacy forms (``"Gram 5"``, ``"gram-12"``, etc.) are accepted on
    read and folded to the integer form so an older CSV upgrades
    transparently. Values without digits pass through unchanged so
    downstream tooling can still flag them.
    """
    s = (raw or "").strip()
    if not s:
        return s
    digits = re.findall(r"\d+", s)
    if not digits:
        return s
    return str(int(digits[0]))


def decode_csv_bytes(raw: bytes, path: Path, logger: logging.Logger) -> str:
    """Decode an Excel-edited CSV, tolerant of whichever encoding Excel chose.

    The pipeline writes ``utf-8-sig``, but a technical author who edits the
    file in Excel and uses *Save As → "CSV (Comma delimited)"* (the
    convenient default) gets the file back in the Windows ANSI code page
    (cp1252), **not** UTF-8 — so a strict ``utf-8`` read dies on the first
    non-ASCII byte (a vessel name, a ``£`` or a ``°``). That is why the
    operator has had to reach for the awkward *"CSV (MS-DOS)"* option.

    We therefore try UTF-8 first (covering our own output and Excel's
    *"CSV UTF-8"*), then fall back to cp1252 so the plain *"CSV (Comma
    delimited)"* save round-trips too. cp1252 maps almost every byte, so
    this never raises; at worst an exotic glyph is mildly mangled — visible
    in the cell for the author to fix — rather than crashing the whole run.
    This is boundary-forgiveness (constitution VII): the file came back
    from a human's Excel, not from our own deterministic writer.
    """
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw.decode("utf-8-sig")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        # DEBUG, not WARNING: the plain *"CSV (Comma delimited)"* save is a
        # supported round-trip (we decode cp1252 here and the writer emits
        # ``utf-8-sig`` again), so this is a routine note for the debug log,
        # not a console nag the operator must act on. Kept off stdout (the
        # stream handler is INFO) but recorded in the per-stage log for the
        # air-gapped maintainer.
        logger.debug(
            "%s is not UTF-8; decoded as Windows-1252 (cp1252), the encoding "
            "Excel's 'CSV (Comma delimited)' save produces. Handled — the data "
            "round-trips cleanly. Save as 'CSV UTF-8' if you want a byte-exact "
            "BOM-prefixed file.",
            path,
        )
        return raw.decode("cp1252")


def read_csv(path: Path) -> list[dict]:
    """Read the intermediate CSV with strict header validation (FR-014).

    ``gram_id`` cells are normalised to the canonical ``"Gram NN"`` form
    so downstream grouping treats ``"12"``, ``"Gram 12"``, and ``"Gram 12 "``
    as the same gram.
    """
    text = decode_csv_bytes(path.read_bytes(), path, LOGGER)
    with io.StringIO(text, newline="") as fh:
        reader = csv.DictReader(fh)
        actual = tuple(reader.fieldnames or ())
        missing = [c for c in CSV_COLUMNS if c not in actual]
        if missing:
            raise ValueError(
                f"CSV missing required columns: {missing}\n"
                f"Actual header: {actual}"
            )
        rows: list[dict] = []
        for row in reader:
            row = dict(row)
            row["gram_id"] = _normalise_gram_id(row.get("gram_id", ""))
            # Stamp the source-file line (header is line 1) so a downstream
            # abort can name the exact row. ``reader.line_num`` is correct even
            # when a quoted cell spans lines. Not a CSV column — purely in
            # memory; see ``_SOURCE_LINE``.
            row[_SOURCE_LINE] = reader.line_num
            rows.append(row)
    return rows


def check_row_identity(rows: list[dict]) -> list[str]:
    """Verify the row-identity tuple is unique across ``rows``.

    Per ``contracts/csv-schema.md`` the unique row key is
    ``(publication, chapter, gram_id, topic_type, sequence)``. Two rows
    sharing that tuple mean two source grams were silently merged at
    the CSV-editing stage — typically a refactor where the author moved
    a gram into a chapter that already had a gram with the same
    ``gram_id`` and forgot to renumber. Without this check the generator
    happily folds both into one topic, dropping the second analysis
    section and interleaving the two grams' GLC sections.

    Returns the list of human-readable error strings (one per
    collision); empty means the CSV is clean. The first occurrence of
    each duplicate tuple is reported as the anchor, so the author can
    decide which side to renumber.
    """
    first_seen: dict[tuple, tuple[int, dict]] = {}
    errors: list[str] = []
    for line_no, row in enumerate(rows, start=2):  # +1 header, 1-based
        # Prefer the line stamped by ``read_csv`` (correct even with quoted
        # multi-line cells); fall back to the positional index for synthetic
        # rows that never came through ``read_csv``.
        line_no = row.get(_SOURCE_LINE, line_no)
        # The key is the path the gram lands at: publication + effective
        # chapter + effective doc + effective gram number + topic_type +
        # sequence. Two rows sharing it mean two distinct grams resolve to
        # the same week + number without renumbering (feature 008) — the
        # generator would otherwise silently merge them into one topic.
        #
        # The identity columns are Zone-A data our extractor produces and the
        # author must not edit (constitution VII): a blank one builds a key
        # with an empty component that silently collides, so we fail loud here
        # rather than coerce to "". (``read_csv`` guarantees the columns are
        # *present*; ``require_field`` guards their *values*.) ``gram_id`` is
        # required too — validated explicitly since it reaches the key via
        # ``_effective_gram_id``.
        require_field(row, "gram_id", line_no=line_no)
        key = (
            require_field(row, "publication", line_no=line_no),
            _effective_chapter(row),
            _effective_doc(row), _gram_num(_effective_gram_id(row)),
            require_field(row, "topic_type", line_no=line_no),
            require_field(row, "sequence", line_no=line_no),
        )
        if key in first_seen:
            anchor_line, anchor = first_seen[key]
            errors.append(
                f"Duplicate gram slot at CSV line {line_no} "
                f"(first seen at line {anchor_line}): "
                f"publication={key[0]!r} effective_chapter={key[1]!r} "
                f"effective_doc={key[2]!r} gram_number={key[3]!r} "
                f"topic_type={key[4]!r} sequence={key[5]!r}. "
                f"Two distinct grams "
                f"(gram_id={anchor.get('gram_id', '')!r} from chapter="
                f"{anchor.get('chapter', '')!r} vs gram_id="
                f"{row.get('gram_id', '')!r} from chapter="
                f"{row.get('chapter', '')!r}) resolve to the same week + "
                f"number — run deduplicate_csv.py to renumber the collision."
            )
        else:
            first_seen[key] = (line_no, row)
    return errors


def check_main_chapter_assigned(rows: list[dict]) -> list[str]:
    """Verify every ``main`` row resolves to a week (a non-empty chapter slug).

    Since the week folders are pulled up to the top level of the main
    ditamap (replacing the single ``Grams`` folder), a ``main`` row with no
    effective chapter has no week sub-document to nest under — its gram would
    sit naked at the map root, flooding the nav. A no-week ``main`` deck
    (e.g. Pub10, whose ``target_chapter`` an analyst hasn't filled in yet)
    is therefore a fail-fast error: the analyst must assign the week before
    final emission, exactly as an un-renumbered collision must be deduped.

    The effective chapter is ``target_chapter`` else ``chapter`` (feature
    008); ``_normalise_chapter`` yields an empty slug only when that value is
    blank (or punctuation/whitespace-only). Returns the list of
    human-readable error strings (one per offending row); empty means every
    ``main`` row is assigned a week.
    """
    errors: list[str] = []
    for line_no, row in enumerate(rows, start=2):  # +1 header, 1-based
        line_no = row.get(_SOURCE_LINE, line_no)  # prefer stamped line
        if row.get("publication", "") != "main":
            continue
        eff_chapter = _effective_chapter(row)
        _, _, slug = _normalise_chapter(eff_chapter)
        if not slug:
            errors.append(
                f"Unassigned week on main row at CSV line {line_no}: "
                f"gram_id={row.get('gram_id', '')!r} from "
                f"chapter={row.get('chapter', '')!r} has a blank effective "
                f"chapter (target_chapter={row.get('target_chapter', '')!r}). "
                f"Fill in target_chapter with the week number so the gram "
                f"lands under a Week folder."
            )
    return errors


# -----------------------------------------------------------------------------
# Helpers
# -----------------------------------------------------------------------------

_SLUG_NON_ALNUM = re.compile(r"[^a-z0-9]+")


def slugify(text: str) -> str:
    """Lower-case, ASCII, hyphen-separated slug with collapsed runs (R3)."""
    ascii_only = text.encode("ascii", "ignore").decode("ascii").lower()
    return _SLUG_NON_ALNUM.sub("-", ascii_only).strip("-")


# Known filename misspellings in the legacy corpus, corrected on the way into
# the DITA tree so published hrefs read consistently (e.g. an analysis sheet
# authored as ``analaysis.doc`` → ``analaysis.png`` is emitted as
# ``analysis.png``). Applied to the slugified *target* name only: the source
# file is still read from its real, misspelled on-disk name. Keyed on the
# slug form (post-``slugify``) so multi-word names (``analaysis sheet`` →
# ``analaysis-sheet``) are corrected too. Kept in sync with
# snapshot_analysis_docs.ANALYSIS_NAME_MISSPELLINGS, which recognises the same
# typo when rendering the sheet.
_ASSET_NAME_CORRECTIONS = (("analaysis", "analysis"),)


def slugify_asset_name(filename: str) -> str:
    """Slugify a filename while preserving its extension (lower-cased).

    Example: ``"Lofar 1 ABC.PNG"`` → ``"lofar-1-abc.png"``. The original
    extension is kept so DITA-OT and downstream consumers can still
    classify the asset by suffix. Known legacy misspellings
    (``_ASSET_NAME_CORRECTIONS``) are normalised so the emitted filename and
    every href referencing it read consistently.
    """
    p = Path(filename)
    stem = slugify(p.stem)
    for wrong, right in _ASSET_NAME_CORRECTIONS:
        stem = stem.replace(wrong, right)
    suffix = p.suffix.lower()
    return f"{stem}{suffix}" if stem else f"asset{suffix}"


def resolve_image_href(png_path: str, image_root: Path, topic_dir: Path) -> str:
    """Return ``png_path`` resolved against ``image_root``, relative to ``topic_dir``."""
    if not png_path:
        return ""
    target = (image_root / png_path).resolve(strict=False)
    try:
        rel = target.relative_to(topic_dir.resolve(strict=False))
        return rel.as_posix()
    except ValueError:
        # Compute a relative POSIX path that may use ``..`` segments.
        import os
        rel_str = os.path.relpath(target, topic_dir.resolve(strict=False))
        return Path(rel_str).as_posix()


def _relpath_posix(target: Path, start_dir: Path) -> str:
    """Return ``target`` as a POSIX path relative to ``start_dir`` (may use ``..``).

    Mirrors the ``os.path.relpath`` branch of ``resolve_image_href`` but for
    two *output* locations: the file a redirected lofar links to (in the
    master gram's folder) and the redirected gram's own folder. Used by the
    deduplication redirect branch (feature 006) so a redirected href is the
    same kind of ``../``-bearing relative path the generator already emits.
    """
    import os
    rel_str = os.path.relpath(
        target.resolve(strict=False), start_dir.resolve(strict=False),
    )
    return Path(rel_str).as_posix()


def _rewrite_glc_filename(source: Path, target: Path, wav_name: str) -> bool:
    """Copy the ``.glc`` at ``source`` to ``target``, repointing it at ``wav_name``.

    A ``.wav``-backed ``.glc`` names its audio in ``data_source/filename``,
    as the original corpus filename (``"Lofar 1_b.wav"``). ``copy_asset``
    slugifies every asset it copies, so the audio lands beside the topic as
    ``lofar-1-b.wav`` and the verbatim-copied ``.glc`` used to name a file
    that was not there — every one of them, in every publication (issue
    #177). The reference is rewritten here to the sibling the generator
    actually wrote, so the on-PC GLC viewer resolves it from the DITA tree
    and from the published output alike.

    Only that one element's text changes: the file is parsed and
    re-serialised with ``ElementTree``, which round-trips every ``.glc`` in
    the audited corpus byte-for-byte, and ``copystat`` restores the source
    mtime, so re-running over an unchanged tree rewrites byte- and
    stat-identical files (R9).

    Returns ``True`` when the rewrite was written. Returns ``False``
    (writing nothing) when the ``.glc`` cannot be parsed or carries no
    ``data_source/filename`` to repoint — the caller then falls back to a
    verbatim copy, keeping the boundary forgiving: an anomalous config file
    still travels with its gram rather than aborting the run.
    """
    try:
        tree = ET.parse(source)
    except ET.ParseError as exc:
        LOGGER.warning(
            "GLC malformed, copied verbatim (its audio reference is left "
            "as-authored and may not resolve): %s: %s", source, exc,
        )
        return False
    element = tree.getroot().find("data_source/filename")
    if element is None:
        LOGGER.warning(
            "GLC has no data_source/filename, copied verbatim (nothing to "
            "repoint at %s): %s", wav_name, source,
        )
        return False
    element.text = wav_name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(
        ET.tostring(tree.getroot(), encoding="utf-8", xml_declaration=True)
    )
    shutil.copystat(source, target)
    return True


def copy_asset(
    src_relpath: str, image_root: Path, topic_dir: Path,
    target_name: str | None = None,
    glc_audio_name: str | None = None,
) -> tuple[str, Path | None]:
    """Copy the referenced asset next to its topic and return ``(href, written)``.

    The asset is renamed to a slugified version of its source filename
    (e.g. ``"Lofar 1 ABC.png"`` → ``"lofar-1-abc.png"``). Each gram has
    its own folder so two grams sharing an original filename never
    collide; the slug keeps hrefs URL-safe.

    ``target_name`` overrides the derived filename with an explicit stable
    basename (e.g. ``"demon.png"`` for a demon image whose source name varies);
    the caller is responsible for its uniqueness within the topic folder.

    ``glc_audio_name`` marks the asset as a ``.wav``-backed ``.glc`` and names
    the audio copy sitting beside it: the copy's ``data_source/filename`` is
    repointed at that name (see ``_rewrite_glc_filename``) instead of keeping
    the original corpus name the slugified copy no longer has.

    If ``src_relpath`` is empty, returns ``("", None)``.

    If the source file is missing, a warning is logged and the intended
    local filename is still returned. The href in the topic XML therefore
    stays stable across runs, and dropping the asset in at the expected
    path and re-running the generator will resolve the dangling reference
    without any topic-file churn.
    """
    if not src_relpath:
        return "", None
    source = image_root / src_relpath
    if target_name is None:
        target_name = slugify_asset_name(Path(src_relpath).name)
    target = topic_dir / target_name
    # Testing aid: when --stub-wav is set, every .wav copy is sourced from
    # the stub file but keeps its slugified per-gram filename — the name the
    # paired .glc is repointed at (``glc_audio_name``), so the reference
    # resolves to the stub exactly as it resolves to real audio. Keeps
    # gramframe functional with a silent stub and slims the DITA tree for
    # transit between systems.
    if _STUB_WAV_PATH is not None and source.suffix.lower() == ".wav":
        source = _STUB_WAV_PATH
    if source.is_file():
        topic_dir.mkdir(parents=True, exist_ok=True)
        if glc_audio_name and _rewrite_glc_filename(
            source, target, glc_audio_name,
        ):
            return target_name, target
        # ``copy2`` preserves the source mtime so two consecutive generator
        # runs against an unchanged source tree produce byte- and stat-
        # identical assets, preserving the idempotency contract (R9).
        shutil.copy2(source, target)
        return target_name, target
    LOGGER.warning("Asset missing, href will dangle: %s", source)
    return target_name, None


def _gram_num(gram_id: str) -> str:
    """Return the on-disk numeric segment for ``gram_id``, zero-padded to 2.

    Used to build deterministic, two-digit DITA paths and topic IDs
    (``gram-05/gram_05.dita``, ``id="gram_05"``) regardless of how the
    CSV cell is written — ``"5"``, ``"05"``, or the legacy ``"Gram 05"``
    all resolve to ``"05"``. Three-digit corpora work too (``"123"`` →
    ``"123"``) because the format width is a minimum, not a max.
    """
    digits = re.findall(r"\d+", gram_id)
    if not digits:
        return "00"
    return f"{int(digits[0]):02d}"


def _gram_folder_name(gram_id: str) -> str:
    """Return the per-gram folder name, e.g. ``"gram-01"``."""
    return f"gram-{_gram_num(gram_id)}"


def _topic_filename(gram_id: str) -> str:
    """Return the per-gram topic filename, e.g. ``"gram_01.dita"``."""
    return f"gram_{_gram_num(gram_id)}.dita"


def _topic_id(gram_id: str) -> str:
    """Return the topic ``id`` attribute, e.g. ``"gram_01"``."""
    return f"gram_{_gram_num(gram_id)}"


def _effective_gram_id(row: dict) -> str:
    """The gram number the row lands at: ``target_gram_id`` else ``gram_id``.

    Feature 008: when several source decks fold into one week folder, the
    dedupe step renumbers colliding grams into the optional ``target_gram_id``
    column. The generator derives every per-gram name (folder, topic filename,
    topic id, ``Gram NN`` title) from this effective value so a renumbered gram
    gets a clean, unique path; ``gram_id`` is preserved as provenance.
    """
    return (row.get("target_gram_id", "") or "").strip() or row.get("gram_id", "")


def _effective_chapter(row: dict) -> str:
    """Chapter the row will land in after refactoring. Falls back to source."""
    return row.get("target_chapter") or row.get("chapter", "")


def _effective_doc(row: dict) -> str:
    """Deck filename the row will land in after refactoring — always empty.

    No publication carries a per-document folder tier. ``main`` is flat at
    ``main/week-N/gram-NN/``; every **non-main** publication
    (``progress-test-N``, ``AAAC-final-assessment``, …) is named per source deck
    in ``classify_publication``, so each maps to exactly **one** deck and a
    ``doc`` tier could never disambiguate two decks — it only ever added a
    redundant folder echoing the publication name (e.g.
    ``progress-test-1/instructor-progress-test-1-grams/``).

    Forcing the effective doc to ``""`` for **all** publications keeps the topic
    path, the ditamap href, and the ``check_row_identity`` collision key
    consistently doc-less in one place. The CSV's ``target_doc`` column is now
    ignored here (deprecated like ``wav_treatment``, retained only for
    round-trip compatibility), so a stray value never reintroduces the tier.
    """
    return ""


def _doc_slug(target_doc: str) -> str:
    """Slugified stem of a target-deck filename for use as a path segment.

    Empty input → empty output, so a missing ``target_doc`` omits the
    deck level from the output path entirely.
    """
    if not target_doc:
        return ""
    return slugify(Path(target_doc).stem)


_INSTRUCTOR_PREFIX_RE = re.compile(r"^(Instructor )", re.IGNORECASE)
_WEEK_NUMBER_RE = re.compile(r"^\d+$")


def _normalise_chapter(raw: str) -> tuple[str | None, str, str]:
    """Split an "Instructor "-prefixed chapter name and compute its slug.

    Returns ``(audience_prefix, display_remainder, slug)`` where the
    prefix is wrapped in ``<ph audience="-trainee">`` at emit time so
    the student edition's trainee filter strips it, leaving the
    display-remainder as the visible chapter navtitle.

    The slug is computed from the *remainder* only, so the chapter
    folder name in the DITA source tree never contains the substring
    "instructor" (case-insensitive). Both editions render the same
    chapter at the same path below their edition segment (FR-014,
    FR-016).

    A bare-integer chapter ``N`` (feature 008's four-week ``main`` IA) expands
    to display ``Week N`` and slug ``week-N`` — the editable ``target_chapter``
    holds the terse week number, expanded only at emit time.

    Examples:

    >>> _normalise_chapter("Instructor Week 1 Grams")
    ('Instructor ', 'Week 1 Grams', 'week-1-grams')
    >>> _normalise_chapter("Instructor Pub10_Ed22B_Updated")
    ('Instructor ', 'Pub10_Ed22B_Updated', 'pub10-ed22b-updated')
    >>> _normalise_chapter("2")
    (None, 'Week 2', 'week-2')
    >>> _normalise_chapter("Plain Chapter Without Prefix")
    (None, 'Plain Chapter Without Prefix', 'plain-chapter-without-prefix')
    >>> _normalise_chapter("")
    (None, '', '')
    """
    if _WEEK_NUMBER_RE.match(raw):
        week = str(int(raw))  # strip any leading zeros
        return None, f"Week {week}", f"week-{week}"
    match = _INSTRUCTOR_PREFIX_RE.match(raw)
    if match is None:
        return None, raw, slugify(raw)
    prefix = match.group(1)
    remainder = raw[len(prefix):]
    return prefix, remainder, slugify(remainder)


def _publication_root(out_dir: Path, row: dict) -> Path:
    """Return the per-publication root.

    Layout: ``{out}/{pub}/[{doc_slug}/]`` for non-main publications and
    ``{out}/main/{chapter_slug}/[{doc_slug}/]`` for the main pub. The
    ``doc_slug`` segment is only inserted when ``target_doc`` is
    populated, keeping pre-refactor CSVs producing the original layout.
    """
    pub = row["publication"]
    doc_slug = _doc_slug(_effective_doc(row))
    if pub != "main":
        root = out_dir / pub
    else:
        _, _, chapter_slug = _normalise_chapter(_effective_chapter(row))
        root = out_dir / "main" / chapter_slug
    if doc_slug:
        root = root / doc_slug
    return root


def _topic_dir_for_row(out_dir: Path, row: dict) -> Path:
    """Return the directory the topic + its asset live in.

    Each gram gets its own sub-directory so the original asset filenames
    can be preserved (slugified) without colliding across grams in the
    same chapter. The folder is named from the *effective* gram number
    (``target_gram_id`` else ``gram_id``), so a renumbered gram (feature
    007) lands at its clean, unique ``gram-NN`` path.
    """
    return _publication_root(out_dir, row) / _gram_folder_name(_effective_gram_id(row))


# -----------------------------------------------------------------------------
# Large-asset deduplication: master index (feature 006)
# -----------------------------------------------------------------------------

@dataclass
class MasterTarget:
    """Where a redirected lofar links to: the master gram's copy.

    ``topic_dir`` is the master gram's output folder; ``link_basename`` is
    the slugified filename of the asset a redirector links to within it —
    the image for an image lofar, the ``.glc`` for an audio lofar (the link
    target of the ``.glc``/``.wav`` pair, FR-009). See data-model.md Entity 3.
    """

    topic_dir: Path
    link_basename: str


def _master_index_key(png_path: str, asset_suffix: str, row: dict) -> tuple:
    """Master-index key for an asset-owning row or for its redirector.

    Audio rows are keyed by view as well as path (issue #78): a redirected
    ``.wav`` row links to the *master's* ``.glc``, so it must resolve only
    to a master presenting the same ``(time_end, bandwidth, bandcentre)``
    window — ``deduplicate_csv.py`` only pairs rows whose views match, so
    building the lookup key from the redirector's own values makes key
    equality exactly view equality (and lets two masters share one ``.wav``
    path with different views). The frequency view is the band pair
    ``(bandwidth, bandcentre)`` (issue #87): two grams with equal bandwidth
    but a different band centre are genuinely different views. Image
    redirects stay path-only: the row's own time/freq ride in its
    gram-config table, so byte-identical images are interchangeable across
    views.
    """
    if asset_suffix == ".wav":
        # The view fields (``time_end``/``bandwidth``/``bandcentre``) only drive
        # GramFrame rendering, which happens for *images*, not ``.wav`` output —
        # a ``.wav`` row emits a plain link to its ``.glc`` and never renders a
        # gram-config table. So these fields are boundary-forgiving here (they
        # originate in the external ``.glc``): a blank one degrades to "" rather
        # than aborting. When the values *are* present they still refine the
        # key, so two masters windowing one recording differently stay distinct
        # (issues #78, #87); when absent, blank-view rows simply share a key.
        return ("wav", png_path,
                row.get("time_end", "") or "",
                row.get("bandwidth", "") or "",
                row.get("bandcentre", "") or "")
    return ("img", png_path)


def build_master_index(
    rows: list[dict], out_dir: Path,
) -> dict[tuple, MasterTarget]:
    """Map every non-redirected asset-owning row's index key → ``MasterTarget``.

    The **index pass** (feature 006, R4): a redirected row carries the
    master row's ``png_path`` in ``master_png_path``; this index lets the
    emit pass resolve that key (combined with the redirector's own view
    for ``.wav`` rows — see ``_master_index_key``) to the master's output
    location and link filename. Only non-redirected rows (empty
    ``master_png_path``) are recorded — they are the masters. Rows without
    a usable asset extension are skipped. Building this is pure in-memory
    work over already-loaded rows and emits nothing, so it is inert when
    no row redirects (FR-010).
    """
    index: dict[tuple, MasterTarget] = {}
    for row in rows:
        if (row.get("master_png_path", "") or "").strip():
            continue  # redirected row — never itself a master
        png = row.get("png_path", "") or ""
        if not png:
            continue
        asset_suffix = Path(png).suffix.lower()
        if asset_suffix == ".wav":
            glc = row.get("glc_path", "") or ""
            if not glc:
                continue
            link_basename = slugify_asset_name(Path(glc).name)
        elif asset_suffix in (".png", ".jpg", ".jpeg", ".gif"):
            link_basename = slugify_asset_name(Path(png).name)
        else:
            continue
        topic_dir = _topic_dir_for_row(out_dir, row)
        index[_master_index_key(png, asset_suffix, row)] = MasterTarget(
            topic_dir, link_basename,
        )
    return index


# -----------------------------------------------------------------------------
# XML emission
# -----------------------------------------------------------------------------

def _pretty_indent(elem: ET.Element, level: int = 0, indent: str = "  ") -> None:
    """Indent ``elem`` in place, preserving mixed-content elements verbatim.

    A mixed-content element — one whose ``text`` or whose children's ``tail``
    carry non-whitespace characters — is left untouched (its children are
    still descended into so any nested block elements get indented). This
    keeps DITA titles like ``<title>Gram 34<ph> - FR Reliant</ph></title>``
    byte-stable while still pretty-printing the block structure around them.
    """
    children = list(elem)
    if not children:
        return
    has_text = bool(elem.text and elem.text.strip())
    has_inline_tail = any(c.tail and c.tail.strip() for c in children)
    if has_text or has_inline_tail:
        for child in children:
            _pretty_indent(child, level + 1, indent)
        return
    inner_pad = "\n" + indent * (level + 1)
    closing_pad = "\n" + indent * level
    elem.text = inner_pad
    for child in children:
        _pretty_indent(child, level + 1, indent)
        child.tail = inner_pad
    children[-1].tail = closing_pad


def _serialise(root: ET.Element, doctype: str = "") -> str:
    """Serialise ``root`` to a UTF-8 XML string with LF endings.

    ``doctype`` is an optional preamble (XML declaration + ``<!DOCTYPE>``)
    prepended verbatim — see ``TOPIC_DOCTYPE`` / ``MAP_DOCTYPE``. Oxygen's
    DITA Maps Manager (and Author) classifies a file as DITA by its DOCTYPE
    public ID; without it a bare ``<map>``/``<topic>`` is rejected with
    "This file does not appear to be a DITA map". The preamble is therefore
    emitted into the source tree rather than only injected at publish time.

    Output is pretty-printed for human review while preserving mixed-content
    elements (titles, paragraphs with inline phrases) byte-for-byte.
    """
    _pretty_indent(root)
    body = ET.tostring(root, encoding="unicode")
    # ElementTree uses self-closing for empty elements; that matches the
    # contract examples (e.g. <image .../>, <link .../>).
    return f"{doctype}{body}\n"


def _append_provenance_data(section: ET.Element, original_path: str) -> None:
    """Append the redirected-lofar provenance ``<data>`` element (feature 006).

    Emitted as the **last** child of a redirected lofar ``<section>``:
    ``<data name="original-asset-path" value="…"/>``. Its presence alone
    flags the lofar as redirected (FR-007) and anchors reversal (FR-008);
    ``<data>`` is part of the standard DITA metadata domain (DTD-valid, no
    specialisation) and is suppressed from default trainee XHTML (FR-006).
    ``value`` is the original local path of the **link target** — the row's
    ``png_path`` for an image lofar, its ``glc_path`` for an audio lofar
    (never the ``.wav``).
    """
    ET.SubElement(section, "data", {
        "name": ORIGINAL_ASSET_PATH, "value": original_path,
    })


def _parse_freq_num(value: str) -> float | None:
    """Parse a numeric frequency string, or ``None`` when blank/non-numeric."""
    try:
        return float((value or "").strip())
    except (TypeError, ValueError):
        return None


def _format_freq_num(value: float) -> str:
    """Format a frequency value deterministically.

    Integer-valued results render with no decimal point (``400``, ``0``);
    non-integer results (from an odd ``bandwidth``) render with trailing
    zeros stripped (``200.5``). Keeps output stable for the determinism diff.
    """
    if value == int(value):
        return str(int(value))
    return ("%f" % value).rstrip("0").rstrip(".")


def _derive_freq_band(bandwidth: str, bandcentre: str) -> tuple[str, str]:
    """Derive ``(freq_start, freq_end)`` from a band's width and centre (issue #87).

    The band spans ``bandwidth/2`` either side of ``bandcentre``:
    ``freq_start = bandcentre - bandwidth/2``, ``freq_end = bandcentre +
    bandwidth/2``. Degrades gracefully (research R3): a blank/non-numeric
    ``bandcentre`` falls back to the legacy interpretation (band starts at
    zero, ends at ``bandwidth`` — i.e. ``bandcentre == bandwidth/2``); a
    blank/non-numeric ``bandwidth`` yields blank limits rather than crashing.
    """
    bw = _parse_freq_num(bandwidth)
    if bw is None:
        return "", ""
    bc = _parse_freq_num(bandcentre)
    if bc is None:
        return "0", _format_freq_num(bw)
    half = bw / 2
    return _format_freq_num(bc - half), _format_freq_num(bc + half)


def _append_gramframe_table(
    parent: ET.Element, image_href: str, time_end: str,
    bandwidth: str, bandcentre: str,
    lofar_index: int,
) -> ET.Element:
    """Append one ``<section>`` containing a GramFrame ``gram-config`` table.

    The HTML produced by DITA-OT carries ``class="gram-config"`` on the
    table; the GramFrame browser bundle (``gramframe.bundle.js``) auto-
    detects this class on ``DOMContentLoaded`` and rewrites the table
    into an interactive spectrogram view. See
    ``specs/001-pptx-dita-migration/contracts/gramframe.md``.

    The two named ``<colspec>`` elements are required so DITA-OT emits
    ``colspan="2"`` on the image row — without them the image cell
    renders with ``colspan="1"`` and GramFrame rejects the table.

    ``lofar_index`` is the 1-based position of this Lofar among its gram's
    *image* GLC rows (assigned in render order, see ``emit_gram_topic``;
    ``.wav``-backed rows are numbered separately as ``WAV N``). It drives a
    stable ``<title>`` (``Lofar N``) and section ``id`` (``lofar-N``) so the
    source decks' inconsistent labels (some "Lofar 1/2", some bare "Lofar",
    some a single numbered one) become a uniform incremental sequence, and so
    the floating nav panel can target each Lofar with an in-page anchor.
    """
    return _append_gramframe_section(
        parent, image_href, time_end, bandwidth, bandcentre,
        section_id=_lofar_anchor_id(lofar_index),
        title=f"Lofar {lofar_index}", outputclass="lofar-stage",
    )


def _append_gramframe_section(
    parent: ET.Element, image_href: str, time_end: str,
    bandwidth: str, bandcentre: str, *,
    section_id: str, title: str, outputclass: str,
) -> ET.Element:
    """Append one GramFrame ``gram-config`` ``<section>`` with a given identity.

    Shared body for the Lofar and demon (issue #151) GramFrame blocks: same
    table shape (``class="gram-config"`` + two named ``<colspec>`` so DITA-OT
    emits ``colspan="2"`` on the image row, which GramFrame requires), differing
    only in the section ``id``/``title``/``outputclass``.
    """
    section = ET.SubElement(parent, "section", {
        "id": section_id, "outputclass": outputclass,
    })
    ET.SubElement(section, "title").text = title
    table = ET.SubElement(section, "table", {"outputclass": "gram-config"})
    tgroup = ET.SubElement(table, "tgroup", {"cols": "2"})
    ET.SubElement(tgroup, "colspec", {"colname": "c1", "colnum": "1"})
    ET.SubElement(tgroup, "colspec", {"colname": "c2", "colnum": "2"})
    tbody = ET.SubElement(tgroup, "tbody")
    image_row = ET.SubElement(tbody, "row")
    image_entry = ET.SubElement(image_row, "entry", {"namest": "c1", "nameend": "c2"})
    ET.SubElement(image_entry, "image", {
        "href": image_href, "placement": "break", "align": "center",
    })
    freq_start, freq_end = _derive_freq_band(bandwidth, bandcentre)
    for label, value in (
        ("time-start", "0"),
        ("time-end", time_end),
        ("freq-start", freq_start),
        ("freq-end", freq_end),
    ):
        r = ET.SubElement(tbody, "row")
        ET.SubElement(r, "entry").text = label
        ET.SubElement(r, "entry").text = value
    return section


def _demon_anchor_id(index: int) -> str:
    """Stable id for the *index*-th demon section within a gram (``demon``/``demon-N``)."""
    return "demon" if index == 1 else f"demon-{index}"


def _append_demon_gramframe(
    parent: ET.Element, image_href: str, time_end: str,
    bandwidth: str, bandcentre: str, demon_index: int,
) -> ET.Element:
    """Append a demon GramFrame section (issue #151), leading the gram's page.

    The demon is an ordinary inline image GramFrame (time period = image pixel
    height, band = 0 - 40 Hz baked into its marker upstream) carrying no audience
    restriction, so it renders in every edition. ``demon_index`` drives a stable
    ``Demon`` / ``Demon N`` title and ``demon`` / ``demon-N`` anchor.
    """
    title = "Demon" if demon_index == 1 else f"Demon {demon_index}"
    return _append_gramframe_section(
        parent, image_href, time_end, bandwidth, bandcentre,
        section_id=_demon_anchor_id(demon_index),
        title=title, outputclass="demon-stage",
    )


# Stable id on the analysis-sheet section so the floating nav panel's
# instructor-only entry can target it with an in-page ``<xref>``.
ANALYSIS_SECTION_ID = "analysis-sheet"


def _lofar_anchor_id(index: int) -> str:
    """Stable id for the *index*-th Lofar section within a gram.

    Each gram's *image*-backed Lofars are numbered incrementally in render
    order (``Lofar 1`` … ``Lofar N``); this anchors section ``id="lofar-N"``
    so the floating nav panel's ``#topic/lofar-N`` xref scrolls straight to
    it. Audio rows have their own sequence — see ``_wav_anchor_id``.
    """
    return f"lofar-{index}"


def _wav_anchor_id(index: int) -> str:
    """Stable id for the *index*-th audio (``.wav``-backed) section in a gram.

    Audio sections are numbered independently of the Lofars (``WAV 1`` …
    ``WAV M``), so a gram of image, audio, audio, image renders as Lofar 1,
    WAV 1, WAV 2, Lofar 2 — each sequence contiguous.
    """
    return f"wav-{index}"


def _append_edition_marker(body: ET.Element) -> None:
    """Prepend the hidden instructor-only edition marker as the first child of a
    topic body, so every rendered page carries the per-edition signal the shared
    stylesheet reads (see ``EDITION_MARKER_OUTPUTCLASS``). The empty ``<p>``
    renders nothing useful on its own — the theme hides ``.gf-persistent``
    — its presence/absence is the whole payload.
    """
    body.insert(0, ET.Element("p", {
        "audience": "-trainee", "outputclass": EDITION_MARKER_OUTPUTCLASS,
    }))


def _append_debug_provenance(
    body: ET.Element, first: dict, analysis_rows: list[dict], eff_gram_id: str,
) -> None:
    """Append the temporary source-provenance debug block (``--debug-provenance``).

    The published IA renumbers and re-buckets grams (feature 008: several source
    decks fold into ``main/week-N/``, and within-week collisions renumber via
    ``target_gram_id``), so a published ``week-N/gram-NN`` no longer matches the
    original publication / week / gram number an operator would search for in the
    source PPTX. This block restores that mapping on the rendered page:

    - source **publication** and **chapter** (the immutable source deck title),
    - the original **gram_id** vs. the **published** week + gram number,
    - for the analysis sheet, its **source path** and whether it resolved — the
      direct pointer when chasing a missing analysis image.

    Rendered as an instructor-only ``<note>`` (``audience="-trainee"``) so it
    never leaks into a student edition; ``outputclass="debug-provenance"`` lets
    the theme style or hide it. Temporary: gated off by default and removed
    simply by dropping the flag.
    """
    _, published_chapter, _ = _normalise_chapter(_effective_chapter(first))
    note = ET.SubElement(body, "note", {
        "audience": "-trainee",
        "outputclass": "debug-provenance",
        "type": "other",
        "othertype": "Source provenance (debug)",
    })

    def _line(label: str, value: str) -> None:
        p = ET.SubElement(note, "p")
        p.text = f"{label}: {value}"

    _line("Source publication", first.get("publication", ""))
    _line("Source chapter (deck)", first.get("chapter", ""))
    _line("Source gram number", first.get("gram_id", ""))
    _line(
        "Published as",
        f"{published_chapter or first.get('publication', '')}"
        f" / gram {_gram_num(eff_gram_id)}",
    )
    if analysis_rows:
        analysis_png = analysis_rows[0].get("png_path", "") or ""
        _line("Analysis image source", analysis_png or "(no analysis hyperlink)")
        warnings = analysis_rows[0].get("warnings", "") or ""
        if warnings:
            _line("Analysis warnings", warnings)


def _inject_static_edition_marker(text: str, source: Path) -> str:
    """Return *text* (a static DITA page) with the instructor-only edition
    marker inserted as the first child of its topic body.

    String surgery (not an XML round-trip) keeps the author's formatting
    byte-for-byte everywhere except the one inserted line. A page with no
    recognised body-group element is returned unchanged with a warning — its
    rendered page then can't drive the shared edition stylesheet, but
    generation still succeeds (graceful degradation).
    """
    marker = (
        f'\n    <p audience="-trainee" '
        f'outputclass="{EDITION_MARKER_OUTPUTCLASS}"/>'
    )
    new_text, count = _STATIC_BODY_OPEN_RE.subn(
        lambda m: m.group(0) + marker, text, count=1,
    )
    if count == 0:
        LOGGER.warning(
            "Static page %s has no topic body; edition marker not stamped "
            "(its page can't drive the shared edition stylesheet).", source,
        )
        return text
    return new_text


def _append_seven_questions_section(body: ET.Element, href: str) -> None:
    """Append the 7 Questions image section to a gram body.

    The section carries ``audience="student-only"`` so it ships in the
    student edition only — the instructor DITAVAL strips it. Instructors
    still reach the 7 Questions image via the root-level nav topic
    (``7_questions.dita``); it is not repeated on every gram page.
    In the student edition the analysis section (``audience="-trainee"``)
    is filtered out too, making this the first visible content on the page.
    """
    section = ET.SubElement(body, "section", {
        "id": SEVEN_QUESTIONS_SECTION_ID,
        "audience": STUDENT_ONLY_AUDIENCE,
        "outputclass": "seven-questions",
    })
    ET.SubElement(section, "title").text = SEVEN_QUESTIONS_TOPIC_TITLE
    ET.SubElement(section, "image", {
        "href": href, "placement": "break", "align": "center",
    })


def _append_gram_nav_panel(
    parent: ET.Element, topic_id: str, stage_entries: list[tuple[str, str]],
    has_analysis: bool, has_seven_q: bool = False,
) -> None:
    """Append the floating gram navigation panel.

    On a long gram page the reader wants to jump straight to a numbered
    Lofar — and, for the instructor, the Analysis Sheet — from anywhere.
    We emit a single ``<p outputclass="gram-nav">`` carrying one in-page
    ``<xref>`` per content section. Where it lands is the theme's business:
    the production Oxygen publish moves it into the WebHelp toolbar and lays
    it out as a horizontal bar (``theme/gram-nav-bar/``, issue #179). The
    ``publish_html.py`` dev preview carries no stylesheet, so there it is just
    a paragraph of links at the foot of the topic.

    ``stage_entries`` is the gram's demon/Lofar/WAV sections as
    ``(anchor_id, label)`` in the order they were rendered, so the panel
    reads down the page rather than re-deriving an order of its own — the
    Lofar and WAV sequences interleave (``Lofar 1``, ``WAV 1``, ``Lofar 2``)
    whenever the source deck interleaved them.

    The stage links are unfiltered, so the panel ships in *both* the
    instructor and student editions. A final ``<xref audience="-trainee">``
    to the analysis-sheet section is appended only when the gram has one;
    the trainee profile elides just that entry (its target section is
    instructor-only too, so the student edition never ships a dangling
    anchor). Earlier this panel was the instructor-only Analysis-Sheet pill
    (issue #91); it now serves students and instructors alike.

    When ``has_seven_q`` is True a leading ``audience="student-only"`` xref
    to the ``seven-questions`` section is prepended. The student edition
    keeps it (scrolling to the first visible content, the 7 Questions
    image); the instructor DITAVAL strips both this entry and its target
    section, so the instructor panel never ships a dangling anchor.

    Emitted only when there is something to jump to.
    """
    if not stage_entries and not has_analysis and not has_seven_q:
        return
    panel = ET.SubElement(parent, "p", {"outputclass": "gram-nav"})
    if has_seven_q:
        xref = ET.SubElement(panel, "xref", {
            "audience": STUDENT_ONLY_AUDIENCE,
            "href": f"#{topic_id}/{SEVEN_QUESTIONS_SECTION_ID}",
        })
        xref.text = SEVEN_QUESTIONS_TOPIC_TITLE
    for anchor_id, label in stage_entries:
        xref = ET.SubElement(panel, "xref", {
            "href": f"#{topic_id}/{anchor_id}",
        })
        xref.text = label
    if has_analysis:
        xref = ET.SubElement(panel, "xref", {
            "audience": "-trainee",
            "href": f"#{topic_id}/{ANALYSIS_SECTION_ID}",
        })
        xref.text = "Analysis Sheet"


def _append_analysis_section(
    parent: ET.Element, href: str,
) -> None:
    """Append the instructor-only analysis-sheet section.

    DOCX assets are linked via ``<xref>`` (the trainee opens them in
    Word); PNG assets are embedded inline as ``<image>``. The section
    carries ``audience="-trainee"`` so the trainee profile elides the
    analysis sheet entirely.
    """
    section = ET.SubElement(parent, "section", {
        "id": ANALYSIS_SECTION_ID,
        "audience": "-trainee", "outputclass": "analysis-sheet",
    })
    title = ET.SubElement(section, "title")
    title.text = "Analysis Sheet"
    if not href:
        return
    suffix = Path(href).suffix.lower().lstrip(".")
    if suffix in ("png", "jpg", "jpeg"):
        ET.SubElement(section, "image", {
            "href": href, "placement": "break", "align": "center",
        })
    else:
        p = ET.SubElement(section, "p")
        xref = ET.SubElement(p, "xref", {
            "href": href, "format": suffix or "html", "scope": "local",
        })
        xref.text = "Analysis Sheet"


def _append_glc_viewer_link(
    parent: ET.Element, glc_href: str, wav_index: int, wav_href: str = "",
) -> ET.Element:
    """Append a GLC-viewer link block (§1.3) to the gram body.

    Emitted instead of a GramFrame table when the GLC's inner
    ``data_source/filename`` is a ``.wav``: there is no pre-rendered
    spectrogram to embed, so the gram page links to the ``.glc`` itself
    and the on-PC GLC viewer reads the file and resolves the adjacent
    ``.wav`` for live aural analysis. The companion ``.wav`` is copied
    next to the ``.glc`` by the caller and named here in a ``<data>``
    element (``wav_href``, issue #177): nothing else in the topic mentions
    it — the audio is named only inside the ``.glc``, which a publisher
    treats as an opaque resource — so without that reference DITA-OT and
    Oxygen copy the ``.glc`` into the published output and leave its audio
    behind. ``<data>`` renders as nothing, so the page is unchanged; it
    carries no ``audience``, so the audio reaches every edition. Passing an
    empty ``wav_href`` (the redirected pair, whose audio lives beside the
    master ``.glc`` it links to and is carried by the master's own topic)
    emits no such reference.

    An audio link is **not** a Lofar — it resolves to no spectrogram image —
    so it is titled ``WAV N`` on its own 1..M sequence (``wav_index``,
    assigned in render order by ``emit_gram_topic``) and anchored at
    ``id="wav-N"``. Labelling it ``Lofar N`` off the shared image counter
    misled readers into expecting a LOFAR gram behind the link.

    The title is synthesised rather than taken from the row's
    ``display_text``: the legacy decks label the audio links ``Lofar N``
    too (every one of them in the audited corpus), which is the very
    mislabelling this block exists to correct. ``display_text`` stays in the
    CSV for round-tripping; it is not rendered.
    """
    label = f"WAV {wav_index}"
    section = ET.SubElement(parent, "section", {
        "id": _wav_anchor_id(wav_index), "outputclass": "wav-stage",
    })
    ET.SubElement(section, "title").text = label
    p = ET.SubElement(section, "p")
    xref = ET.SubElement(p, "xref", {
        "href": glc_href, "format": "glc", "scope": "local",
    })
    xref.text = label
    if wav_href:
        ET.SubElement(p, "data", {
            "name": COMPANION_AUDIO_PATH, "href": wav_href,
            "format": "wav", "scope": "local",
        })
    return section


def emit_gram_topic(
    gram_rows: list[dict], out_dir: Path, image_root: Path,
    master_index: dict[tuple, MasterTarget] | None = None,
    seven_q: bool = False,
) -> tuple[list[Path], list[dict], int]:
    """Write a single ``gram_NN.dita`` carrying every block for one gram.

    The body contains, in order:

    1. The analysis-sheet section (DOCX link or embedded PNG), once,
       wrapped with ``audience="-trainee"`` (instructor-only).
    2. The 7 Questions image section (``audience="student-only"`` — the
       instructor DITAVAL strips it), when ``seven_q`` is True. In the
       student edition the analysis section is filtered out too, so this
       section appears first on the page; instructors don't get it here at
       all (they have the root-level 7_questions.dita nav topic instead).
    2a. The demon GramFrame block(s) (``topic_type="demon"``, issue #151),
       in CSV ``sequence`` order — an inline image GramFrame (time period =
       image pixel height, band = 0 - 40 Hz) with no audience restriction, so
       it leads the gram in every edition (the first visible block for a
       student, since analysis is filtered out).
    3. One block per ``topic_type="glc"`` row, in CSV ``sequence``
       order. The block shape is chosen by the extension of the asset
       named inside the ``.glc`` (carried through as ``png_path``):

       - ``.png`` / ``.jpg`` / ``.gif`` → GramFrame ``gram-config`` table
         embedding the image (`dita-topic-schema.md` §1.2). This is
         the shape `gramframe.bundle.js` recognises.
       - ``.wav`` → an ``<xref>`` linking to the ``.glc`` itself
         (§1.3); both the ``.glc`` and the named ``.wav`` are copied
         into the per-gram folder so the on-PC GLC viewer can find
         the audio when a student opens the link.

       The two shapes are titled and numbered on **independent** 1..N
       sequences — ``Lofar 1``…``Lofar N`` for the images, ``WAV 1``…
       ``WAV M`` for the audio — so an audio link is never presented as a
       LOFAR gram it cannot show.

    Rows whose ``png_path`` is empty or carries any other extension
    are skipped with a warning recorded in ``skipped.txt``.
    """
    analysis_rows = [r for r in gram_rows if r["topic_type"] == "analysis"]
    demon_rows = [r for r in gram_rows if r["topic_type"] == "demon"]
    demon_rows.sort(key=lambda r: int(r["sequence"]) if r["sequence"].isdigit() else 0)
    glc_rows = [r for r in gram_rows if r["topic_type"] == "glc"]
    glc_rows.sort(key=lambda r: int(r["sequence"]) if r["sequence"].isdigit() else 0)

    first = (analysis_rows or glc_rows or demon_rows)[0]
    eff_gram_id = _effective_gram_id(first)
    gram_num = _gram_num(eff_gram_id)
    topic_dir = _topic_dir_for_row(out_dir, first)
    topic_dir.mkdir(parents=True, exist_ok=True)
    topic_path = topic_dir / _topic_filename(eff_gram_id)

    topic_id = _topic_id(eff_gram_id)
    topic = ET.Element("topic", {"id": topic_id})
    title = ET.SubElement(topic, "title")
    title.text = f"Gram {gram_num}"
    if first.get("vessel_name"):
        ph = ET.SubElement(title, "ph", {
            "audience": "-trainee", "outputclass": "vessel-name",
        })
        ph.text = f" - {first['vessel_name']}"
    body = ET.SubElement(topic, "body")
    _append_edition_marker(body)
    if _DEBUG_PROVENANCE:
        _append_debug_provenance(body, first, analysis_rows, eff_gram_id)

    written: list[Path] = []
    skipped: list[dict] = []
    index = master_index or {}
    redirected = 0

    def _resolve_redirect(r: dict) -> MasterTarget | None:
        """Return the master this row redirects to, or ``None``.

        A row is redirected iff ``master_png_path`` is non-empty *and*
        resolves in the master index. For a ``.wav`` row the lookup key
        also carries the row's own ``(time_end, bandwidth, bandcentre)``
        view, so the redirect only resolves to a master whose ``.glc``
        presents the same window (issue #78, #87). A non-empty-but-unresolvable target
        (missing/blank master, or no master with the matching view) is
        logged as a WARNING and treated as non-redirected so the asset is
        copied locally instead (FR-014).

        A master in a *different publication* is refused the same way
        (issue #164). The redirect href is relative from this gram's folder
        to the master's, so a cross-publication master emits
        ``../../../<other-pub>/…`` — a reference out of the publication
        folder, which costs far more than the bytes it saves: DITA-OT then
        roots the job at the parent of the map's folder and pushes the whole
        publication a tier deeper than its own ``index.html`` and links, so
        every page 404s. ``deduplicate_csv.py`` no longer groups across
        publications, but a CSV deduplicated by an older build still carries
        such targets, and self-contained beats deduplicated every time.
        """
        key = (r.get("master_png_path", "") or "").strip()
        if not key:
            return None
        suffix = Path(r.get("png_path", "") or "").suffix.lower()
        target = index.get(_master_index_key(key, suffix, r))
        if target is None:
            LOGGER.warning(
                "Redirect target not resolvable for %s/%s/%s seq=%s: "
                "master_png_path=%r %s; copying asset locally instead.",
                r["publication"], r["gram_id"], r["topic_type"],
                r["sequence"], key,
                "has no master row with a matching (time_end, bandwidth, bandcentre) view"
                if suffix == ".wav" else "not found",
            )
            return None
        pub_root = (out_dir / require_field(r, "publication")).resolve(strict=False)
        master_dir = target.topic_dir.resolve(strict=False)
        if pub_root not in master_dir.parents and master_dir != pub_root:
            LOGGER.warning(
                "Redirect target for %s/%s/%s seq=%s lies outside the "
                "publication: master_png_path=%r resolves to %s. Copying the "
                "asset locally instead — a cross-publication redirect would "
                "leave %s referencing another publication's folder, which "
                "nests the published output an extra level deep.",
                r["publication"], r["gram_id"], r["topic_type"],
                r["sequence"], key, master_dir, r["publication"],
            )
            return None
        return target

    if analysis_rows:
        analysis_row = analysis_rows[0]
        href, copied = copy_asset(
            analysis_row.get("png_path", ""), image_root, topic_dir,
        )
        if copied is not None:
            written.append(copied)
        _append_analysis_section(body, href)
        # Feature 013: park the sheet's editable Word original beside the image
        # it produced. Deliberately *unreferenced* — the topic XML does not link
        # it, so the published output is unchanged and no reader ever sees it.
        # It is here for the analyst who later has to amend the sheet and would
        # otherwise be hunting the legacy source tree for it. Empty for the
        # decks that only ever supplied an image; the pipeline never invents one.
        analysis_doc = (analysis_row.get("analysis_doc_path", "") or "").strip()
        if analysis_doc:
            doc_ext = Path(analysis_doc).suffix.lower()
            _, doc_copied = copy_asset(
                analysis_doc, image_root, topic_dir,
                target_name=f"{ANALYSIS_DOC_STEM}{doc_ext}",
            )
            if doc_copied is not None:
                written.append(doc_copied)

    if seven_q:
        # Relative path from the per-gram topic folder up to the publication
        # root where 7_questions.png was copied.  The depth varies (week tier
        # for main, optional doc tier for both) so we compute it at runtime.
        pub = first["publication"]
        pub_dir = out_dir / pub
        seven_q_href = _relpath_posix(pub_dir / SEVEN_QUESTIONS_IMAGE, topic_dir)
        _append_seven_questions_section(body, seven_q_href)

    # Demon GramFrame(s) (issue #151) lead the gram content: after the
    # analysis/7-questions sections, before every Lofar. Shown to all audiences
    # (no restriction), so in the student editions -- where analysis is filtered
    # -- the demon is the first block on the page. Each demon image is copied
    # beside the topic under a stable ``demon.png`` / ``demon-N.png`` name so its
    # href needs no ``../`` traversal.
    # (anchor id, label) for every stage section actually rendered, in render
    # order — the floating nav panel is built from this at the end.
    stage_entries: list[tuple[str, str]] = []
    demon_count = 0
    for row in demon_rows:
        png_path = row.get("png_path", "") or ""
        if not png_path:
            reason = "demon row has no png_path"
            LOGGER.error(
                "Skipping row %s/%s/%s seq=%s: %s",
                row["publication"], row["gram_id"], row["topic_type"],
                row["sequence"], reason,
            )
            skipped.append(_skip_record(row, reason))
            continue
        demon_count += 1
        ext = Path(png_path).suffix.lower() or ".png"
        target_name = ("demon" if demon_count == 1 else f"demon-{demon_count}") + ext
        image_href, copied = copy_asset(
            png_path, image_root, topic_dir, target_name=target_name)
        if copied is not None:
            written.append(copied)
        demon_section = _append_demon_gramframe(
            body, image_href,
            row.get("time_end", ""),
            row.get("bandwidth", ""), row.get("bandcentre", ""),
            demon_count,
        )
        stage_entries.append(
            (demon_section.get("id"), demon_section.find("title").text))

    # The Lofars (image-backed) and the WAV links (audio-backed) carry
    # *independent* 1..N sequences: a ``.wav`` GLC resolves to no spectrogram,
    # so numbering it off the Lofar counter labelled audio links "Lofar 4" and
    # promised a LOFAR gram that does not exist behind the link.
    lofar_index = 0
    wav_index = 0
    for row in glc_rows:
        png_path = row.get("png_path", "") or ""
        asset_suffix = Path(png_path).suffix.lower()

        if asset_suffix in (".png", ".jpg", ".jpeg", ".gif"):
            master = _resolve_redirect(row)
            if master is not None:
                # Redirected: link to the master copy, copy nothing locally,
                # and record the original local path for reversal (feature 006).
                href = _relpath_posix(master.topic_dir / master.link_basename, topic_dir)
                lofar_index += 1
                section = _append_gramframe_table(
                    body, href,
                    row.get("time_end", ""),
                    row.get("bandwidth", ""), row.get("bandcentre", ""),
                    lofar_index,
                )
                _append_provenance_data(section, png_path)
                stage_entries.append(
                    (_lofar_anchor_id(lofar_index), f"Lofar {lofar_index}"))
                redirected += 1
                continue
            image_href, copied = copy_asset(png_path, image_root, topic_dir)
            if copied is not None:
                written.append(copied)
            lofar_index += 1
            _append_gramframe_table(
                body, image_href,
                row.get("time_end", ""),
                row.get("bandwidth", ""), row.get("bandcentre", ""),
                lofar_index,
            )
            stage_entries.append(
                (_lofar_anchor_id(lofar_index), f"Lofar {lofar_index}"))
            continue

        if asset_suffix == ".wav":
            glc_path = row.get("glc_path", "") or ""
            if not glc_path:
                reason = "wav-typed GLC row has no glc_path to link to"
                LOGGER.error(
                    "Skipping row %s/%s/%s seq=%s: %s",
                    row["publication"], row["gram_id"], row["topic_type"],
                    row["sequence"], reason,
                )
                skipped.append(_skip_record(row, reason))
                continue
            master = _resolve_redirect(row)
            if master is not None:
                # Redirected audio pair: link to the master ``.glc`` (FR-009);
                # neither ``.glc`` nor ``.wav`` is copied — the large ``.wav``
                # stays adjacent to the master ``.glc``. Record the ``.glc``
                # link-target path (not the ``.wav``) for an exact inverse.
                glc_href = _relpath_posix(
                    master.topic_dir / master.link_basename, topic_dir,
                )
                wav_index += 1
                section = _append_glc_viewer_link(body, glc_href, wav_index)
                _append_provenance_data(section, glc_path)
                stage_entries.append(
                    (_wav_anchor_id(wav_index), f"WAV {wav_index}"))
                redirected += 1
                continue
            # The audio is copied first so its slugified sibling name is
            # known: the .glc copy is repointed at it (issue #177), and the
            # topic names it too so publishers carry it into the output.
            wav_href, wav_copied = copy_asset(png_path, image_root, topic_dir)
            glc_href, glc_copied = copy_asset(
                glc_path, image_root, topic_dir, glc_audio_name=wav_href,
            )
            if glc_copied is not None:
                written.append(glc_copied)
            if wav_copied is not None:
                written.append(wav_copied)
            wav_index += 1
            _append_glc_viewer_link(body, glc_href, wav_index, wav_href)
            stage_entries.append(
                (_wav_anchor_id(wav_index), f"WAV {wav_index}"))
            continue

        if not png_path:
            reason = "png_path missing"
        else:
            reason = f"unsupported asset extension {asset_suffix!r}"
        LOGGER.error(
            "Skipping row %s/%s/%s seq=%s: %s",
            row["publication"], row["gram_id"], row["topic_type"],
            row["sequence"], reason,
        )
        skipped.append(_skip_record(row, reason))

    # Floating nav panel: one in-page jump per rendered stage section — demon,
    # Lofar, WAV — in page order (both editions), plus an instructor-only
    # Analysis Sheet link and (when present) a leading 7 Questions link.
    # Appended last so it lists only the sections that actually rendered (a
    # skipped row claims no number); position:fixed in the theme means DOM
    # order doesn't affect placement.
    _append_gram_nav_panel(
        body, topic_id, stage_entries, bool(analysis_rows), has_seven_q=seven_q,
    )

    # Navigation back to the publication index is delivered by the page
    # chrome (a future custom header bar), not by per-topic related-links:
    # the historical ``<related-links>`` pointed at a ``gram-index.dita``
    # that was never generated, producing a 404 in every gram page.

    _write_text(topic_path, _serialise(topic, TOPIC_DOCTYPE))
    return [topic_path] + written, skipped, redirected


# -----------------------------------------------------------------------------
# Dispatcher (R8)
# -----------------------------------------------------------------------------

@dataclass
class EmitResult:
    written: list[Path]
    skipped: list[dict]
    errors: int


def _gram_groups(rows: list[dict]) -> "OrderedDict[tuple, list[dict]]":
    """Group rows into grams, preserving CSV order.

    A "gram" is the rows sharing ``(publication, effective_chapter,
    effective_doc, effective_gram_number)`` — the path the gram lands at.
    After the dedupe step renumbers within-week collisions (feature 008),
    distinct grams carry distinct effective numbers, so each forms its own
    group. Any *un-renumbered* collision is caught by ``check_row_identity``
    (which aborts before grouping), so two distinct grams never merge here.
    """
    groups: OrderedDict[tuple, list[dict]] = OrderedDict()
    for row in rows:
        key = (
            require_field(row, "publication"),  # Zone-A; constitution VII
            _effective_chapter(row),
            _effective_doc(row),
            _gram_num(_effective_gram_id(row)),
        )
        groups.setdefault(key, []).append(row)
    return groups


def _skip_record(row: dict, reason: str) -> dict:
    return {
        "publication": row["publication"],
        "chapter": row.get("chapter", ""),
        "gram_id": row["gram_id"],
        "topic_type": row["topic_type"],
        "sequence": row["sequence"],
        "reason": reason,
    }


# -----------------------------------------------------------------------------
# Ditamaps (FR-012)
# -----------------------------------------------------------------------------

def _append_map_title(root: ET.Element, base_title: str) -> None:
    """Append ``<title>{base_title}<ph audience="-trainee"> — Instructor Version</ph></title>``.

    The audience-tagged suffix means the trainee filter renders just
    ``base_title``; the unfiltered (instructor) build renders the
    full decorated form. The ``<title>`` *child* element replaces the
    legacy ``title=`` attribute on ``<map>`` so inline markup can carry
    the audience tag.
    """
    title = ET.SubElement(root, "title")
    title.text = base_title
    ph = ET.SubElement(title, "ph", {"audience": "-trainee"})
    ph.text = " — Instructor Version"


def _chapter_topic_stem(slug: str) -> str:
    """Topic filename stem (and topic ``id``) for a chapter slug.

    Mirrors the gram convention (folders hyphenated, topic files
    underscored): slug ``week-2`` → stem ``week_2`` → ``week-2/week_2.dita``
    with ``id="week_2"``. Slugs never contain underscores (``slugify`` maps
    every non-alphanumeric run to a hyphen), so the substitution is
    collision-free. A stem that would start with a digit is prefixed so the
    topic ``id`` stays a valid XML ID.
    """
    stem = slug.replace("-", "_")
    if not stem[:1].isalpha():
        stem = f"chapter_{stem}"
    return stem


def emit_main_chapter_topics(rows: list[dict], out_dir: Path) -> list[Path]:
    """Write one chapter topic — a navigable *sub-document* — per effective
    ``main`` chapter, at ``main/<slug>/<stem>.dita``, and return the paths.

    The ditamap nests each week's gram topicrefs under a ``<topicref>`` to
    this topic (not a nav-only ``<topichead>``), so every renderer gives the
    week its own page at the top level of the map. The topic body contains a
    ``<ul outputclass="gram-index">`` of ``enterBtn``-styled links — one per
    gram in the week, sorted by ascending gram number — so clicking a week
    lands directly on the gram-selection page without an extra hop (issue #130).

    The title is decomposed by ``_normalise_chapter``: a leading
    "Instructor " (case-insensitive) is wrapped in ``<ph audience="-trainee">``
    so the trainee filter strips it, exactly as the chapter navtitles did.
    Chapterless rows (empty slug) get no chapter topic; ``main`` rejects
    them fail-fast in ``check_main_chapter_assigned`` before this runs.
    """
    written: list[Path] = []
    for slug, (raw_chapter, chapter_rows) in _main_chapters(rows).items():
        if not slug:
            continue
        audience_prefix, display_remainder, _ = _normalise_chapter(raw_chapter)
        topic = ET.Element("topic", {"id": _chapter_topic_stem(slug)})
        title = ET.SubElement(topic, "title")
        if audience_prefix is None:
            title.text = display_remainder
        else:
            ph = ET.SubElement(title, "ph", {"audience": "-trainee"})
            ph.text = audience_prefix
            ph.tail = display_remainder
        body = ET.SubElement(topic, "body")
        _append_edition_marker(body)

        # Gram-selection button list: deduplicated, sorted by gram number.
        seen: set[str] = set()
        gram_entries: list[tuple[int, str, str]] = []
        for row in chapter_rows:
            doc_slug = _doc_slug(_effective_doc(row))
            gram_dir = _gram_folder_name(_effective_gram_id(row))
            uniq = f"{doc_slug}/{gram_dir}" if doc_slug else gram_dir
            if uniq in seen:
                continue
            seen.add(uniq)
            eff_gram_id = _effective_gram_id(row)
            gram_num = int(_gram_num(eff_gram_id))
            topic_file = _topic_filename(eff_gram_id)
            # href relative to the chapter topic (in main/<slug>/)
            href = "/".join([s for s in (doc_slug, gram_dir) if s] + [topic_file])
            gram_entries.append((gram_num, href, str(gram_num)))
        gram_entries.sort(key=lambda t: t[0])
        ul = ET.SubElement(body, "ul", {"outputclass": "gram-index"})
        for _, href, label in gram_entries:
            li = ET.SubElement(ul, "li")
            ET.SubElement(li, "xref", {
                "href": href, "format": "dita", "outputclass": "enterBtn",
        })

        chapter_dir = out_dir / "main" / slug
        chapter_dir.mkdir(parents=True, exist_ok=True)
        path = chapter_dir / f"{_chapter_topic_stem(slug)}.dita"
        _write_text(path, _serialise(topic, TOPIC_DOCTYPE))
        written.append(path)
    return written


def discover_static_pages(static_root: Path) -> list[str]:
    """Return the common static page filenames (top-level ``*.dita`` under
    ``static_root``) in nav order: Welcome, Security, then any extras
    alphabetically (feature 010).

    Returns ``[]`` when ``static_root`` is absent or holds no pages, so
    generation degrades gracefully — the ditamaps then carry no shared pages.
    """
    if not static_root.is_dir():
        return []
    names = [p.name for p in static_root.glob("*.dita")]

    def rank(name: str) -> tuple[int, str]:
        try:
            return (STATIC_PAGE_ORDER.index(name), "")
        except ValueError:
            return (len(STATIC_PAGE_ORDER), name)

    return sorted(names, key=rank)


def copy_static_tree(static_root: Path, pub_dir: Path) -> list[Path]:
    """Mirror the ``static_root`` tree into ``pub_dir`` (a per-publication output
    folder), returning the destination paths in a stable order (feature 010).

    The static author keeps each page self-contained with relative hrefs;
    copying the tree verbatim beside the ditamap preserves them — the publish
    stager rewrites only the leading ``<publication>/`` map prefix, never a
    topic-internal href. ``.md`` files (folder docs like README) are skipped.

    Each ``.dita`` page is stamped with the hidden instructor-only edition
    marker (so its rendered page can drive the shared edition stylesheet, like
    every generated topic); the insertion is the only deviation from a verbatim
    copy, and is deterministic. Every other file (images, …) is copied
    byte-for-byte for the determinism contract.
    """
    if not static_root.is_dir():
        return []
    copied: list[Path] = []
    for src in sorted(static_root.rglob("*")):
        if not src.is_file() or src.suffix.lower() == ".md":
            continue
        dst = pub_dir / src.relative_to(static_root)
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.suffix.lower() == ".dita":
            _write_text(dst, _inject_static_edition_marker(
                src.read_text(encoding="utf-8"), src,
            ))
        else:
            shutil.copyfile(src, dst)
        copied.append(dst)
    return copied


def emit_seven_questions_topic(pub_dir: Path, src: Path) -> list[Path]:
    """Emit ``7_questions.dita`` and copy ``7_questions.png`` into ``pub_dir``.

    The topic embeds the image inline so the publication's nav shows it as
    a renderable page (a bare image file cannot be referenced by a ditamap).
    Like all generated topics it carries the instructor-only edition marker.
    The PNG copy is graceful-dangle: if ``src`` is absent a warning is logged
    and the topic is still written with its intended href (dropping the PNG in
    and re-running generates a complete, byte-identical result).

    Returns the list of written destination paths (topic + PNG if copied).
    """
    pub_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []

    image_dest = pub_dir / SEVEN_QUESTIONS_IMAGE
    if src.is_file():
        shutil.copyfile(src, image_dest)
        written.append(image_dest)
    else:
        LOGGER.warning(
            "7 Questions image not found at %s — %s emitted with dangling href "
            "(drop the PNG into the publication folder and re-run to resolve).",
            src, pub_dir / f"{SEVEN_QUESTIONS_TOPIC_STEM}.dita",
        )

    topic = ET.Element("topic", {"id": SEVEN_QUESTIONS_TOPIC_ID})
    ET.SubElement(topic, "title").text = SEVEN_QUESTIONS_TOPIC_TITLE
    body = ET.SubElement(topic, "body")
    _append_edition_marker(body)
    ET.SubElement(body, "image", {
        "href": SEVEN_QUESTIONS_IMAGE,
        "placement": "break", "align": "center",
    })
    topic_path = pub_dir / f"{SEVEN_QUESTIONS_TOPIC_STEM}.dita"
    _write_text(topic_path, _serialise(topic, TOPIC_DOCTYPE))
    written.append(topic_path)
    return written


def _append_static_topicrefs(
    root: ET.Element, static_pages: Iterable[str],
) -> None:
    """Prepend the common static pages as the first top-level ``<topicref>``s.

    Each href is the bare filename: the ditamap lives *inside* its
    publication folder, right beside the copied static pages (feature 010).
    """
    for name in static_pages:
        ET.SubElement(root, "topicref", {"href": name})


GRAMS_TOPIC_STEM = "grams"


def emit_test_grams_topic(
    publication: str, rows: list[dict], out_dir: Path,
) -> Path:
    """Write ``<publication>/grams.dita`` — a navigable landing page for a
    flat (non-``main``) publication, mirroring the ``week_N.dita`` chapter
    topics so Oxygen renders a proper "Grams" page with a bullet-list of
    gram links rather than collapsing to a nav-only ``<topichead>``.
    """
    pub_dir = out_dir / publication
    pub_dir.mkdir(parents=True, exist_ok=True)
    topic = ET.Element("topic", {"id": GRAMS_TOPIC_STEM})
    title_el = ET.SubElement(topic, "title")
    title_el.text = GRAMS_NAVTITLE
    body = ET.SubElement(topic, "body")
    _append_edition_marker(body)

    seen: set[str] = set()
    gram_entries: list[tuple[int, str, str]] = []
    for row in rows:
        if row["publication"] != publication:
            continue
        doc_slug = _doc_slug(_effective_doc(row))
        gram_dir = _gram_folder_name(_effective_gram_id(row))
        uniq = f"{doc_slug}/{gram_dir}" if doc_slug else gram_dir
        if uniq in seen:
            continue
        seen.add(uniq)
        eff_gram_id = _effective_gram_id(row)
        gram_num = int(_gram_num(eff_gram_id))
        topic_file = _topic_filename(eff_gram_id)
        href = "/".join([s for s in (doc_slug, gram_dir) if s] + [topic_file])
        gram_entries.append((gram_num, href, str(gram_num)))
    gram_entries.sort(key=lambda t: t[0])
    ul = ET.SubElement(body, "ul", {"outputclass": "gram-index"})
    for _, href, label in gram_entries:
        li = ET.SubElement(ul, "li")
        # Leave the xref text empty so DITA-OT resolves the link label from
        # the target topic's own <title> (``Gram N - Vessel``), matching the
        # per-week ``main`` index — a hardcoded ``Gram N`` here masked the real
        # gram title (incl. the instructor-visible vessel name) on flat pubs.
        ET.SubElement(li, "xref", {
            "href": href, "format": "dita", "outputclass": "enterBtn",
        })

    path = pub_dir / f"{GRAMS_TOPIC_STEM}.dita"
    _write_text(path, _serialise(topic, TOPIC_DOCTYPE))
    return path


def _main_chapters(rows: list[dict]) -> "OrderedDict[str, tuple[str, list[dict]]]":
    """Group the ``main`` rows by effective-chapter slug, preserving CSV order.

    Chapters are grouped by the *effective* chapter (feature 008: the week
    number a row lands in, ``target_chapter`` else ``chapter``). Maps each
    slug to ``(raw effective chapter, its rows)``; shared by the chapter-topic
    and ditamap emitters so the two always agree on the chapter set.
    """
    chapters: OrderedDict[str, tuple[str, list[dict]]] = OrderedDict()
    for row in rows:
        if row["publication"] != "main":
            continue
        eff_chapter = _effective_chapter(row)
        _, _, slug = _normalise_chapter(eff_chapter)
        if slug not in chapters:
            chapters[slug] = (eff_chapter, [])
        chapters[slug][1].append(row)
    return chapters


def emit_main_ditamap(
    rows: list[dict], out_dir: Path, static_pages: Iterable[str] = (),
    seven_q_page: bool = False,
) -> Path:
    """Write ``main/main.ditamap`` — inside the publication folder — with one
    chapter-topic ``<topicref>`` per week at the **top level** of the map.

    The map lives beside the content it references, so every href is
    folder-relative (``welcome.dita``, ``week-2/gram-07/gram_07.dita``) and
    the publication folder is self-contained: open the map in Oxygen from
    ``dita/main/`` and publish, no path rewriting required. Nothing is
    written at the output root.

    Each chapter (``Week 1`` … ``Week 4``, per feature 008's effective
    chapter) is a real sub-document pulled **up to the top level** of the
    map (replacing the former single ``Grams`` folder): a ``<topicref>`` to
    the chapter topic written by ``emit_main_chapter_topics``, sitting beside
    the common static pages, with the week's gram topicrefs nested one tier
    below it in ascending gram-number order. (CSV order interleaves decks —
    a week's native grams first, then the even-sliced no-week decks'
    renumbered grams — which read as a jumble when rendered.) So the
    top-level nav reads ``Welcome · Security · Week 1 · Week 2 · …``.

    Every ``main`` row must resolve to a week (a non-empty chapter slug);
    an unassigned chapter is rejected fail-fast upstream by
    ``check_main_chapter_assigned`` before this emitter runs, so no gram
    topicref sits naked at the map root. The defensive ``else`` below keeps
    the emitter structural (flat at root) should it ever be called directly
    with such a row.
    """
    pub_dir = out_dir / "main"
    pub_dir.mkdir(parents=True, exist_ok=True)
    map_path = pub_dir / "main.ditamap"

    root = ET.Element("map")
    _append_map_title(root, "Main")
    _append_static_topicrefs(root, static_pages)
    if seven_q_page:
        ET.SubElement(root, "topicref", {
            "href": f"{SEVEN_QUESTIONS_TOPIC_STEM}.dita",
        })
    for slug, _ in _main_chapters(rows).items():
        if slug:
            ET.SubElement(root, "topicref", {
                "href": f"{slug}/{_chapter_topic_stem(slug)}.dita",
            })

    _write_text(map_path, _serialise(root, MAP_DOCTYPE))
    return map_path


def _flat_publication_title(publication: str) -> str:
    """Human-readable map title for a non-``main`` (flat) publication.

    ``progress-test-N`` → ``"Progress Test N"`` (preserves the legacy
    title style from feature 001). A course-code-prefixed assessment keeps
    its code upper-case (``AAAC-final-assessment`` → ``"AAAC Final
    Assessment"``) — ``str.title()`` alone would render it ``"Aaac …"``.
    Any other slug is title-cased with hyphens turned into spaces (e.g.
    ``progress-final-assessment`` → ``"Progress Final Assessment"``). This
    is what gets emitted into the ditamap's ``<title>`` child element; the
    audience-tagged " — Instructor Version" suffix is appended by
    ``_append_map_title``.
    """
    if publication.startswith("progress-test-"):
        n = publication.removeprefix("progress-test-")
        return f"Progress Test {n}"
    head, sep, tail = publication.partition("-")
    if sep and head.isalpha() and head.isupper():
        return f"{head} {tail.replace('-', ' ').title()}"
    return publication.replace("-", " ").title()


def emit_test_ditamap(
    publication: str, rows: list[dict], out_dir: Path,
    static_pages: Iterable[str] = (),
    seven_q_page: bool = False,
) -> Path:
    """Write ``<publication>/<publication>.ditamap`` inside the publication
    folder, with folder-relative hrefs (no ``<publication>/`` prefix).

    The common static pages lead (feature 010); the per-gram topicrefs are
    nested under a ``<topicref href="grams.dita">`` so Oxygen renders a real
    "Grams" landing page (like the week chapter topics in ``main``) rather
    than a nav-only ``<topichead>`` with no content of its own.
    """
    pub_dir = out_dir / publication
    pub_dir.mkdir(parents=True, exist_ok=True)
    map_path = pub_dir / f"{publication}.ditamap"
    root = ET.Element("map")
    _append_map_title(root, _flat_publication_title(publication))
    _append_static_topicrefs(root, static_pages)
    if seven_q_page:
        ET.SubElement(root, "topicref", {
            "href": f"{SEVEN_QUESTIONS_TOPIC_STEM}.dita",
        })
    ET.SubElement(root, "topicref", {
        "href": f"{GRAMS_TOPIC_STEM}.dita",
    })
    _write_text(map_path, _serialise(root, MAP_DOCTYPE))
    return map_path


# -----------------------------------------------------------------------------
# Reports
# -----------------------------------------------------------------------------

# Each profile names BOTH audience tokens the generator stamps, the other
# edition's as an explicit include. An include is DITA-OT's default action
# anyway, so the output is unchanged; what it buys is a quiet build. A token
# the DITAVAL has no rule for makes DITA-OT log "No rule for audience=... was
# found in the DITAVAL file" (DOTJ031I) on every publish, which Oxygen surfaces
# as a warning the operator then has to learn to ignore.
TRAINEE_DITAVAL = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<val>\n'
    '  <prop att="audience" val="-trainee" action="exclude"/>\n'
    '  <prop att="audience" val="student-only" action="include"/>\n'
    '</val>\n'
)


def write_trainee_ditaval(out_dir: Path) -> Path:
    """Emit the DITAVAL profile that the student edition filters with.

    DITA elements authored for instructor-only content carry
    ``audience="-trainee"``; ``publish_html.py`` requires this file to
    exist next to the ditamaps and refuses to build otherwise.
    """
    path = out_dir / "trainee.ditaval"
    _write_text(path, TRAINEE_DITAVAL)
    return path


INSTRUCTOR_DITAVAL = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<val>\n'
    '  <prop att="audience" val="student-only" action="exclude"/>\n'
    '  <prop att="audience" val="-trainee" action="include"/>\n'
    '</val>\n'
)


def write_instructor_ditaval(out_dir: Path) -> Path:
    """Emit the DITAVAL profile that the instructor edition filters with.

    The mirror of ``trainee.ditaval``: DITA elements authored as
    student-only content carry ``audience="student-only"`` (today just the
    in-body 7 Questions section and its nav-panel jump link), and the
    instructor build passes this profile to strip them. Instructors keep
    the 7 Questions image via the root-level ``7_questions.dita`` nav topic,
    which is unfiltered.
    """
    path = out_dir / "instructor.ditaval"
    _write_text(path, INSTRUCTOR_DITAVAL)
    return path


def write_skipped_report(out_dir: Path, skipped: list[dict]) -> Path | None:
    """Write ``skipped.txt`` only when at least one row was skipped."""
    if not skipped:
        return None
    path = out_dir / "skipped.txt"
    lines: list[str] = []
    for s in skipped:
        lines.append(
            f'publication={s["publication"]} chapter={s.get("chapter", "")} '
            f'gram_id="{s["gram_id"]}" topic_type={s["topic_type"]} '
            f'sequence={s["sequence"]} reason="{s["reason"]}"'
        )
    _write_text(path, "\n".join(lines) + "\n")
    return path


# -----------------------------------------------------------------------------
# Orchestration
# -----------------------------------------------------------------------------

def clean_publication_folders(out_dir: Path, publications: list[str]) -> list[str]:
    """Remove each ``out_dir/<pub>`` this run is about to rebuild.

    The publication folder — not the whole ``--out`` tree — is the correct
    unit of the wipe, and the reason is the ditamap. Every run regenerates
    ``<pub>/<pub>.ditamap`` wholesale from the rows it was given, so the folder
    and its map must be rebuilt together: clearing the folder first is what
    makes a gram *deleted from the PPTX* disappear from the DITA tree instead
    of lingering as an orphan the map no longer references. Wiping less than a
    whole publication would leave the tree and its map disagreeing; wiping more
    would destroy the other documents in a suite built up across runs.

    Returns the publications whose folders actually existed and were removed,
    for the caller to log.
    """
    removed = []
    for pub in publications:
        pub_dir = out_dir / pub
        if pub_dir.exists():
            shutil.rmtree(pub_dir)
            removed.append(pub)
    return removed


def main(argv: Iterable[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate DITA from the signed-off CSV")
    parser.add_argument("--csv", required=True, type=Path, dest="csv_path")
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--image-root", required=True, type=Path, dest="image_root")
    parser.add_argument(
        "--stub-wav", type=Path, dest="stub_wav", default=None,
        help="Testing aid: copy this file in place of every .wav asset "
             "(keeps slugified per-gram filenames so paired .glc references "
             "still resolve). Slims the DITA tree for cross-system transit.")
    parser.add_argument(
        "--debug-provenance", action="store_true", dest="debug_provenance",
        default=False,
        help="Temporary debugging aid: stamp each gram topic with a visible "
             "instructor-only block mapping its published week-N/gram-NN back "
             "to the source publication, source chapter/deck title and original "
             "gram_id (plus the analysis image's source path). Helps trace a "
             "published page — e.g. a missing analysis image — to the PPTX it "
             "came from. Off by default.")
    parser.add_argument(
        "--no-debug-provenance", action="store_false", dest="debug_provenance",
        help="Suppress the source-provenance debug block (the default; "
             "overrides an earlier --debug-provenance).")
    parser.add_argument(
        "--static-root", type=Path, dest="static_root", default=Path("static"),
        help="Folder of common static pages (welcome.dita, security.dita, …) "
             "and their image subfolders. Copied verbatim into each publication "
             "folder and referenced as the first ditamap entries, ahead of the "
             "Grams nav folder. Default: ./static. A missing folder yields no "
             "shared pages (a logged warning), not an error.")
    parser.add_argument(
        "--seven-questions", type=Path, dest="seven_questions",
        default=Path("7_questions.png"),
        help="Path to the 7 Questions PNG. Copied into each publication folder "
             "and referenced as a root-level nav topic (7_questions.dita) in "
             "every ditamap and as an unfiltered section at the top of each "
             "gram page (students see it first; instructors see it below the "
             "analysis sheet). Default: ./7_questions.png. A missing file "
             "yields dangling hrefs (drop the PNG in and re-run), not an error.")
    args = parser.parse_args(list(argv) if argv is not None else None)

    setup_logging(Path("generate.log"))

    global _STUB_WAV_PATH
    if args.stub_wav is not None:
        if not args.stub_wav.is_file():
            LOGGER.error("--stub-wav file does not exist: %s", args.stub_wav)
            return 1
        _STUB_WAV_PATH = args.stub_wav.resolve()
        LOGGER.info("Using stub WAV for every .wav copy: %s", _STUB_WAV_PATH)
    else:
        _STUB_WAV_PATH = None

    global _DEBUG_PROVENANCE
    _DEBUG_PROVENANCE = bool(args.debug_provenance)
    if _DEBUG_PROVENANCE:
        LOGGER.info(
            "Debug provenance enabled: each gram topic will carry a visible "
            "instructor-only source-provenance block (temporary).")

    if not args.csv_path.is_file():
        LOGGER.error("CSV does not exist: %s", args.csv_path)
        return 1

    # No run ever wipes the whole --out tree. The generator's blast radius is
    # exactly the publication folders its own CSV produces (below); anything
    # else in the tree belongs to the operator — including, on the target, the
    # hand-maintained content of Z:\dita. Clearing the whole tree is a manual
    # act, done deliberately by hand, not a flag a wrapper can carry.
    args.out.mkdir(parents=True, exist_ok=True)

    try:
        rows = read_csv(args.csv_path)
    except Exception as exc:
        LOGGER.error("Failed to read CSV: %s", exc)
        return 1

    unassigned = check_main_chapter_assigned(rows)
    if unassigned:
        for msg in unassigned:
            LOGGER.error(msg)
        LOGGER.error(
            "Aborting: %d main row(s) have no week assigned. Each week is a "
            "top-level entry in the main ditamap, so every main gram must "
            "land under a week — fill in target_chapter and re-run.",
            len(unassigned),
        )
        return 1

    # A blank Zone-A identity column aborts here (constitution VII): a defect
    # in our own artifact, distinct from the duplicate-identity *warning* below.
    try:
        duplicates = check_row_identity(rows)
    except PipelineDataError as exc:
        LOGGER.error("Aborting: %s", exc)
        return 1
    if duplicates:
        for msg in duplicates:
            LOGGER.warning(msg)
        LOGGER.warning(
            "Continuing despite %d duplicate row identit%s — affected grams "
            "will be merged into one topic with partial content "
            "(later row's analysis section drops, GLC sections interleave). "
            "Run deduplicate_csv.py to renumber before final emission.",
            len(duplicates), "y" if len(duplicates) == 1 else "ies",
        )

    # Every publication this run emits, known before anything is written so
    # each one's folder can be rebuilt from scratch. ``publication`` is a
    # Zone-A identity column already proven non-blank by check_row_identity.
    publications = sorted({r["publication"] for r in rows})

    # Rebuild only the publication folders this run owns. A gram dropped from
    # the PPTX must disappear from the DITA tree, and the ditamap is rewritten
    # wholesale per publication — so the folder and its map are cleared and
    # rebuilt together. Publications *not* in this CSV are left untouched, so a
    # suite of documents can be built up across runs and published one by one.
    removed = clean_publication_folders(args.out, publications)
    if removed:
        LOGGER.info(
            "Rebuilding publication folder(s) from scratch: %s",
            ", ".join(removed))
    preserved = sorted(
        p.name for p in args.out.iterdir()
        if p.is_dir() and p.name not in publications)
    if preserved:
        LOGGER.info(
            "Leaving %d other publication folder(s) in %s untouched: %s "
            "(delete them by hand for a from-scratch rebuild)",
            len(preserved), args.out, ", ".join(preserved))

    written: list[Path] = []
    skipped: list[dict] = []
    errors = 0
    redirected_total = 0
    # Index pass (feature 006): map each master row's png_path to its output
    # location so redirected rows can link to it. Inert when no row redirects.
    # A blank ``.wav`` view field is hard-failed here (constitution VII).
    try:
        master_index = build_master_index(rows, args.out)
        gram_groups = _gram_groups(rows)
    except PipelineDataError as exc:
        LOGGER.error("Aborting: %s", exc)
        return 1
    seven_q_src = args.seven_questions
    seven_q_available = seven_q_src.is_file()
    if not seven_q_available:
        LOGGER.warning(
            "7 Questions image not found at %s — gram topics will carry a "
            "dangling href; drop the file in and re-run to resolve.",
            seven_q_src,
        )

    for key, gram_rows in gram_groups.items():
        try:
            paths, skips, redirected = emit_gram_topic(
                gram_rows, args.out, args.image_root,
                master_index=master_index,
                seven_q=True,
            )
            for path in paths:
                written.append(path)
                LOGGER.info("Wrote %s", path)
            skipped.extend(skips)
            redirected_total += redirected
        except Exception as exc:
            errors += 1
            LOGGER.error("Failed to emit gram %s: %s", key, exc)

    # Common static pages (feature 010): copy the static tree into each
    # publication folder, then reference them as the first ditamap entries.
    static_pages = discover_static_pages(args.static_root)
    if static_pages:
        LOGGER.info("Common static pages (first ditamap entries): %s",
                    ", ".join(static_pages))
    else:
        LOGGER.warning(
            "No static pages found under %s — ditamaps carry only their "
            "content nav (top-level Week folders for main, the Grams folder "
            "for progress tests), no shared Welcome/Security pages.",
            args.static_root)
    for pub in publications:
        copied = copy_static_tree(args.static_root, args.out / pub)
        if copied:
            LOGGER.info("Copied %d static file(s) into %s/", len(copied), pub)

    # 7 Questions topic: copy the PNG and emit a thin wrapper topic into every
    # publication folder, then reference it as a root-level ditamap entry
    # (after static pages, before gram content).
    for pub in publications:
        pub_paths = emit_seven_questions_topic(args.out / pub, seven_q_src)
        LOGGER.info(
            "Wrote 7 Questions topic/image into %s/ (%d file(s))",
            pub, len(pub_paths),
        )

    ditamap_paths: list[Path] = []
    if any(r["publication"] == "main" for r in rows):
        # Week sub-documents: one chapter topic per effective main chapter,
        # referenced (not topichead-ed) by the main ditamap so each week is
        # its own page at the top level of the map.
        chapter_topics = emit_main_chapter_topics(rows, args.out)
        for path in chapter_topics:
            written.append(path)
            LOGGER.info("Wrote %s", path)
        ditamap_paths.append(
            emit_main_ditamap(rows, args.out, static_pages, seven_q_page=True)
        )
        LOGGER.info("Wrote ditamap %s", ditamap_paths[-1])
    for pub in publications:
        if pub != "main":
            grams_topic = emit_test_grams_topic(pub, rows, args.out)
            written.append(grams_topic)
            LOGGER.info("Wrote %s", grams_topic)
            path = emit_test_ditamap(
                pub, rows, args.out, static_pages, seven_q_page=True,
            )
            ditamap_paths.append(path)
            LOGGER.info("Wrote ditamap %s", path)

    ditaval_path = write_trainee_ditaval(args.out)
    LOGGER.info("Wrote DITAVAL profile %s", ditaval_path)
    instructor_ditaval_path = write_instructor_ditaval(args.out)
    LOGGER.info("Wrote DITAVAL profile %s", instructor_ditaval_path)

    skipped_path = write_skipped_report(args.out, skipped)
    if skipped_path is not None:
        LOGGER.info("Wrote skipped report %s", skipped_path)

    LOGGER.info(
        "Generation summary: files=%d ditamaps=%d skipped=%d redirected=%d errors=%d",
        len(written), len(ditamap_paths), len(skipped), redirected_total, errors,
    )
    return 0 if errors == 0 else 1


if __name__ == "__main__":
    rc = main()
    # Preserve CLI exit codes when invoked as a script, but stay silent
    # when invoked from an interactive REPL via runpy.run_path —
    # ``sys.exit`` would otherwise kill the interpreter and break the
    # up-arrow iteration loop. ``sys.ps1`` is only defined in
    # interactive sessions.
    if rc and not hasattr(sys, "ps1"):
        sys.exit(rc)
