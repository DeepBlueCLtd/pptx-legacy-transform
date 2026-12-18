# pptx-legacy-transform

A defensive five-stage pipeline that migrates legacy AAAC PowerPoint
instructor presentations into DITA XML publications matching the
existing pub-9/pub-10 structure. The pipeline is built to remain
debuggable on an air-gapped network without internet or AI
assistance: tiny scripts, a minimal and individually justified set of
dependencies, dual-output logging, and a `unittest`-based test suite.

## Project context

Roughly 15 instructor PowerPoint decks containing ~1,000 acoustic
training "grams" must become DITA topics that the modern publishing
toolchain (Oxygen) renders in both an instructor profile and a
trainee profile. Each gram has a title with vessel name, a hyperlinked
analysis sheet, and one or more `Lofar`-labelled hyperlinks that
**always** point to a `.glc` configuration file. The `.glc` in turn
references a sibling asset: usually a `.png` / `.jpg` / `.gif` (~82%,
pre-rendered spectrogram), occasionally a `.wav` (~18%, raw audio
rendered live by the on-PC GLC viewer). The generator dispatches on
the inner asset extension: image assets are embedded inline, audio
assets are surfaced as a link to the `.glc` (with both `.glc` and
`.wav` copied next to the topic so the viewer can resolve the audio —
the copied `.glc` is repointed at the slugified sibling, and the topic
names the `.wav` in an invisible `<data>` element so the publisher
carries it into the rendered output too).
The pipeline extracts everything into an intermediate CSV, lets the
technical author triage warnings in Excel, then emits the deterministic
DITA tree.

See [`specs/001-pptx-dita-migration/spec.md`](specs/001-pptx-dita-migration/spec.md)
for the source specification and
[`specs/001-pptx-dita-migration/plan.md`](specs/001-pptx-dita-migration/plan.md)
for the implementation plan.

## Prerequisites

- Python 3.9 or later (CPython, standard interpreter; the air-gapped
  target runs WinPython 3.9.4.0)
- The `python-pptx` and `lxml` packages (`pip install python-pptx lxml`)

### Air-gapped install

`python-pptx` is the runtime baseline dependency — kept deliberately
minimal, though not capped at one (see the constitution, Principle I:
each dependency is weighed against air-gap transfer effort and fragility,
and prep-time/optional tools like the LibreOffice renderer and the
optional Pillow trim live off the runtime path). To install on a host
with no internet access, build a wheelhouse on a development VM that does
have internet access, then copy it across.

On the development VM (pinning to the target's interpreter and OS so
the wheelhouse is self-contained):

```bash
pip download python-pptx lxml \
    --python-version 39 --platform win_amd64 \
    --only-binary=:all: -d wheels/
```

On the air-gapped host:

```bash
pip install --no-index --find-links wheels/ python-pptx lxml
```

`requirements.txt` pins the version with `~=` compatibility so wheelhouse
rebuilds remain predictable.

### Renderer prerequisites (analysis sheets)

Feature 007 adds a **prep-time** stage, `snapshot_analysis_docs.py`,
that renders each Word analysis sheet (`*analysis*.doc` / `.docx`) to a
same-stem `.png` sibling so the generator embeds the analysis table
**inline** instead of leaving a click-to-open link that launches MS Word
mid-lesson. Like DITA-OT, the renderer is an **external tool, not bundled
and not a Python runtime dependency**, and is only needed when a Word
analysis sheet has no rendered `.png` yet.

- **LibreOffice headless (`soffice`)** is the default renderer. On a
  development VM with internet, install LibreOffice normally; for the
  air-gapped PC, download the LibreOffice installer on a connected host
  and transfer it across the air-gap (the same posture as DITA-OT). The
  snapshotter invokes `soffice --headless --convert-to png …` once per
  un-rendered sheet.
- Override the command with `--renderer-cmd` to point at a specific
  `soffice` path or an equivalent converter (e.g. MS Word COM automation
  on a Windows site). Quote a path that contains spaces, e.g.
  `--renderer-cmd "C:\Program Files\LibreOffice\program\soffice.exe"`.
- A few corpus sheets don't follow the `*analysis*` naming convention
  (e.g. `X-aaa.doc`, `V III .doc`) and are therefore skipped by the name
  rule — the extractor then flags their gram rows `analysis image not
  rendered`. Opt them in with repeatable `--extra-name` tokens, matched
  exactly like the built-in `analysis` token (case-insensitive substring
  of the filename stem). The token list is per-corpus configuration, so
  it lives in the **parent calling script**, never in the canonical
  script: `run_pipeline.bat` forwards `%SNAPSHOT_EXTRA_ARGS%`
  (`set SNAPSHOT_EXTRA_ARGS=--extra-name "X-aaa" --extra-name "V III"`),
  and the committed `snapshot.py` wrapper appends the
  `EXTRA_ANALYSIS_NAMES` list from its Config block to `sys.argv`:

  ```python
  EXTRA_ANALYSIS_NAMES = ["X-aaa", "V III"]   # sheets named without "analysis"
  for name in EXTRA_ANALYSIS_NAMES:
      sys.argv += ["--extra-name", name]
  ```
- A **misspelling** of the token itself (e.g. `analaysis.doc` — note the
  stray `a`, so `analysis` is not a substring) is recognised out of the
  box via the built-in `ANALYSIS_NAME_MISSPELLINGS` list, no `--extra-name`
  needed. `generate_dita.py` corrects the same misspellings when it names
  the emitted asset, so the copied PNG and its DITA href read `analysis…`
  even though the source file keeps its misspelled on-disk name.
- **Pillow is an *optional* prep-time wheel** used only to trim page
  margins and normalise DPI on the rendered PNG (FR-017). It is imported
  defensively: when Pillow is absent the snapshotter keeps the full-page
  render and logs an INFO line — it never fails and is never required by
  the test suite. To use it, add it to the prep-time wheelhouse
  (`pip download Pillow -d wheels/`); it is **not** installed on the
  pipeline runtime path.

The rendered PNG is a **committed source asset**: the snapshotter is idempotent
(it skips any sheet that already has its sibling `.png`), so the renderer
never runs inside the re-runnable generate/publish loop and re-runs are
byte-identical. The snapshotter renders the **first page** and **detects
multi-page sources** — it still produces the page-1 image but logs a
WARNING (and flags the row) rather than silently truncating; the corpus
is single-landscape-page, so the warning is a safety net for the
exception. A render failure or an unavailable renderer is a WARNING that
defers (the run continues, exit 0) and surfaces in `snapshot.log`, the
end-of-run summary, and the analysis row's `warnings` column — the image
then dangles as an intended local `<image>` href, resolved by dropping
the PNG in and re-running.

The conversion runs in **one direction only**: Word document → PNG. Feature 007
also used to synthesise a `.docx` around any analysis PNG that had no Word
sibling (its FR-018), so that "every sheet exists in both forms". Feature 013
**supersedes that**: the pipeline no longer creates Word documents at all, so
every `.doc`/`.docx` in a source tree is one an author wrote. The reasoning is
in [specs/013-analysis-word-originals/spec.md](specs/013-analysis-word-originals/spec.md)
— in short, the wrapper was only ever created where no editable original
existed, its content was the same picture the gram page already showed, and
once the generator started carrying genuine originals into the DITA tree
(below), a fabricated one made "there is a Word document here" mean nothing.

#### Sweeping the fabricated wrappers

Removing the step does not retract the files earlier runs already wrote. To
clear them from a source tree:

```bash
# Report what would be deleted — the default; deletes nothing.
python scripts/snapshot_analysis_docs.py --content-root source/ --sweep-wrappers

# Delete them, once you have read the list.
python scripts/snapshot_analysis_docs.py --content-root source/ --sweep-wrappers --apply
```

Detection is by **content signature** — the exact five-part zip structure and
drawing name the removed generator wrote — never by filename, timestamp, or
size. An author's own Word document is never matched, even one whose only
visible content is a full-page image; a real `.docx` always carries
styles/settings/docProps parts the fabricated one never had. The sweep is
idempotent, and its failure mode is leaving a file alone rather than deleting
something it should not have.

### The analysis sheet's editable Word original

The analysis image on a gram page is a dead end: it is what the reader sees,
but nobody can amend it. Where the author's Word document still exists,
`generate_dita.py` copies it into the gram's topic folder as
`analysis.doc` / `analysis.docx`, beside the `analysis*.png` it produced —
so an analyst who has to correct a bearing or an identification finds the
source next to the page, instead of hunting the legacy source tree for it.

The copied document is deliberately **unreferenced**: no link, no button, no
mention in the topic XML. The published HTML is byte-identical to what it was
before the feature, and because DITA-OT does not carry unreferenced files into
its output, the Word original lives in `dita/` only — which is where analysts
work. A gram whose sheet only ever existed as an image gets no Word file, and
that is a normal outcome, not a warning; `extract_to_csv.py`'s end-of-run
summary reports how many grams are in that position:

```text
Extraction summary: … analysis_sheets=375 without_word_original=202
```

### Relinking `.wav` grams to pre-rendered images

Some legacy grams are *live-render*: their `.glc` config points at a `.wav`
that the on-PC GLC viewer renders on demand, so the generator surfaces them as
a click-to-open link rather than an inline spectrogram. A **prep-time** stage,
`relink_glc_to_image.py` (wrapper `relink.py`), migrates these to embedded
images. The author exports a replacement image for each gram and **copies it
into the same folder** as the existing `.glc`/`.wav` pair, naming it
`Image <N>-…` (e.g. `Image 1-45 - 99 Hz.jpg`); the script then rewrites every
`.glc` that still points at a `.wav` to reference the matching image. That one
edit is the whole conversion — the generator dispatches purely on the `.glc`'s
inner asset extension, so a `.jpg` target embeds inline where the `.wav` linked
out.

The image is matched to its `.wav` by filename, using whichever of two observed
conventions the wav's own name implies:

- **Numbered wav** — a wav named `WAV <n>` matches the candidate image whose
  number equals `n` (`WAV 1.wav` → `Image 1-0-110 Hz.jpg`).
- **Descriptive wav** — otherwise the image whose name *ends with* the wav's
  name (`45 - 99 Hz.wav` → `Image 1-45 - 99 Hz.jpg`).

Only `Image <N>-…` files are treated as conversion candidates, so pre-existing
topic images (e.g. `lofar-1-i.png`) are never mistaken for replacements. On a
unique match the `.glc` is rewritten and the old `.wav` is moved aside to
`<name>.wav.bak`; a zero or ambiguous match logs a warning and leaves the pair
untouched (drop the right image in and re-run). A `.glc` that already points at
an image is skipped, so the stage is idempotent — safe to re-run as you work
through the corpus folder by folder, verifying each batch with `git diff` since
the sources are versioned. `--dry-run` previews matches without changing
anything; activity is logged to `relink.log`.

### Importing author gram images from a parallel delivery

A second, differently-shaped image intake handles the common case where a gram
has **only** a `.wav`: students only inspect the spectrogram visually, so the
author opens each `.wav` in the analysis tool, screenshots the displayed gram,
and saves it in a **parallel *incoming* tree** under the **wav's own name** —
e.g. `WAV 1.jpg`, `WAVE 3.png`, or `0 - 600 Hz.jpg`. The whole filename stem is
matched against the wav basename. Since issue #148 measures the gram's time
period (`time_end`) from the imported image's pixel height rather than from the
filename, a **duration prefix carries no information** — but the author still
types one on many screenshots (`9m WAV 1.jpg`, `7m20s_0 - 1000 Hz.jpg`), so a
leading duration token is **tolerated** as a fallback (below). The **prep-time**
stage `ingest_gram_images.py` (wrapper `ingest.py`) imports these.

The incoming tree mirrors `source/` but **omits the per-document container
folder**: `incoming/<doc>/<gram>/<image>` maps to
`source/<doc>/<container>/<gram>/`, where `<container>` is the *single*
sub-folder of the source document folder (identified by position, never by
name). One publication omits the container tier and holds its gram folders
directly under the document folder; a document folder with a large flat set of
sub-folders (eight or more) is read as that container-less layout, while an
in-between count (2–7) is reported as ambiguous and skipped.

Matching **folds three systematic kinds of drift** so the operator never
hand-fixes them — at every folder level and image-stem-to-wav:

- **case** — an incoming `WAV 2` matches a source `Wav 2.wav`;
- **hyphen spacing** — an incoming `0 - 1000 Hz` matches a source `0-1000 Hz.wav`
  *and* vice versa (the author is inconsistent about the spaces flanking the
  frequency-range dash);
- **leading duration** — an incoming `9m WAV 1`, `4m10s WAV 2` or
  `7m20s_0 - 1000 Hz` matches a source `WAV 1.wav`, `WAV 2.wav` or
  `0 - 1000 Hz.wav`. The token is whole minutes, optionally minutes-plus-
  seconds, followed by a space or an underscore.

Case and hyphen spacing are folded by a `match_key` (casefold + collapsed
whitespace + spaces stripped from around hyphens) applied to **both** sides. The
duration is handled by `candidate_keys` as a **fallback only** — the whole stem
is tried first and the prefix stripped just for a second attempt, so a source
wav whose own name begins with a duration still matches whole. The copied image
takes the wav's name, so the duration is dropped on import. Everything else —
different tokens, a missing digit — stays exact, so real mistakes are still
reported for the operator to fix.

The stage runs in two phases:

- **Verify** (default, read-only). Matches incoming document and gram folders,
  and image stems, against the `.wav` basenames the gram's `.glc` files
  reference, then writes `ingest_report.txt`: every unmatched folder or image
  with its nearest-candidate suggestions and a *trends* section that aggregates
  systematic drifts (e.g. `token-drift 'WAVE' -> 'WAV' x 14`). The operator
  fixes names in the **incoming** tree by hand and re-runs until it is clean.
  Nothing on disk changes except the report and `ingest.log`.
- **Apply** (`--apply`). For each verified match, copies the image beside its
  `.glc` renamed to the wav's stem in the wav's own casing **and** spacing
  (`WAV 1.jpg` beside `Wav 1.wav` → `Wav 1.jpg`; `0 - 1000 Hz.jpg` beside
  `0-1000 Hz.wav` → `0-1000 Hz.jpg`) and rewrites the `.glc`'s `<filename>` to
  point at it. Nothing else in the `.glc` changes — no `<bitmap_crop_values>` is
  written, because since issue #148 the time period (`time_end`) is measured
  from the imported image's **pixel height** (scan lines), not the `.glc`. Any
  `<update_period>` the `.glc` already carries survives the rewrite untouched,
  so the scan rate it states still scales that height at extraction (#160).

Ambiguity is never guessed: two images folding onto one wav, an image folding
onto two distinct wavs, an image with no matching wav, or a `.glc` already
pointing at an image are each warned, skipped, and counted. Idempotency rides on
the "already points at an image" skip, so it is safe to re-run as you work
through the corpus.

**Divergence from `relink.py`:** that stage moves the superseded `.wav` aside
to `.wav.bak`; `ingest.py` deliberately **leaves the `.wav` in place** — a
future user may want the audio and cannot be assumed able to rename file
suffixes. The generator only copies what the `.glc` references, so the retained
wav never reaches `dita/`.

**Demon images (issue #151).** The same incoming folders may also carry *demon*
images — an alternately-rendered gram view whose filename carries a `Demon`
token, either leading (`Demon - 10m2s 0-40Hz.png`, `Demon - 0-40Hz.png`), a
*numbered* demon (`Demon2- 0 - 40 Hz.jpg` — the digit rides straight after
`Demon`), or after a duration prefix (`4m10s_Demon - 0 - 40 Hz.jpg`). These are
**additive**, not `.wav` replacements, so they skip the stem matching. In the default
verify pass each is listed in a `DEMON IMAGES` report section; `--apply` copies
the image into the source gram folder (original name kept) and writes a
`demon.glc` marker cloned from the folder's first hyperlinked `.glc`, with its
`<filename>` repointed at the image and its band overwritten to the fixed
**0 – 40 Hz** range. Several demons in one folder get `demon.glc`, `demon-2.glc`,
… markers. Later, `extract.py` finds each `demon.glc` in the gram's first Lofar
folder and emits a leading `topic_type="demon"` row (time period = the demon
image's pixel height × the marker's `update_period`, per issues #148/#160;
band = 0 – 40 Hz from the marker), which
the generator renders as the gram's first GramFrame — shown to every audience,
before the Lofars and after the instructor-only analysis sheet. A
`demon_stock.png` at the repo root is the sample image for building demon test
data.

## Folder structure

| Path | Role |
|---|---|
| `extract.py` `dedupe.py` `write.py` `publish.py` `introspect.py` `snapshot.py` `relink.py` `ingest.py` | **Thin REPL wrappers** for the air-gapped target — committed templates that set `sys.argv` and `runpy` a canonical script (see [Running on the air-gapped target machine](#running-on-the-air-gapped-target-machine)). Target-specific paths live only in their Config blocks. |
| `pipeline.py` | **Pipeline orchestrator** (committed template): runs extract → dedupe → write → publish back-to-back in one call, **stopping at the first stage that fails**. `ONLY` in its Config block scopes the whole run to one source folder (a single document); `STAGES` trims which stages run. |
| `scripts/snapshot_analysis_docs.py` | **Prep-time** stage: render each Word `*analysis*` sheet (`.doc`/`.docx`, plus any `--extra-name` opt-ins) to a same-stem `.png` so the analysis table embeds inline (feature 007). Word → PNG only: the pipeline never creates Word documents (feature 013 supersedes FR-018), and `--sweep-wrappers` retracts the picture-only `.docx` files earlier runs fabricated. External LibreOffice renderer, optional Pillow trim — neither on the runtime path. |
| `scripts/relink_glc_to_image.py` | **Prep-time** stage: rewrite each `.glc` that still points at a `.wav` to reference the matching author-supplied `Image <N>-…` image in the same folder, moving the old `.wav` aside to `.wav.bak`; idempotent and re-runnable. See [Relinking `.wav` grams to pre-rendered images](#relinking-wav-grams-to-pre-rendered-images). |
| `scripts/ingest_gram_images.py` | **Prep-time** stage: import author screenshots from a parallel *incoming* tree (`<wav-stem>.<ext>`, optionally with a tolerated `<duration> ` prefix), matching them to wav-backed `.glc` files. Default verify pass reports folder/stem mismatches; `--apply` copies each image beside its `.glc` under the wav's own name and repoints the `.glc` (no `<bottom_crop>` — `time_end` is image-derived, issue #148). Also seeds `demon.glc` markers for any *demon* images in the delivery (issue #151). Leaves the `.wav` in place (diverging from `relink`). See [Importing author gram images from a parallel delivery](#importing-author-gram-images-from-a-parallel-delivery). |
| `scripts/mock_pptx.py` | Synthetic instructor PPTX generator (Story 4). |
| `scripts/introspect_pptx.py` | Structural-report producer for an instructor PPTX (Story 3). |
| `scripts/extract_to_csv.py` | Walk a content tree and emit the intermediate CSV (Story 2). |
| `scripts/generate_dita.py` | Consume the signed-off CSV and emit DITA topics, copied assets, and ditamaps (Story 1, MVP). |
| `scripts/deduplicate_csv.py` | **Optional** post-process: redirect duplicate large (>10 MiB) assets to a single master copy via the additive `master_png_path` column (feature 006), and renumber within-week gram-number collisions via the additive `target_gram_id` column (feature 008). |
| `scripts/rehydrate_dita.py` | **Optional** reverse step: restore a redirected lofar to a self-contained gram using only the generated DITA (feature 006). |
| `scripts/publish_html.py` | Render the generated DITA tree to HTML5 via DITA-OT for development preview (FR-021). |
| `scripts/vendor/` | Publish-time assets (`gramframe.bundle.js`) resolved beside `publish_html.py`. |
| `run_pipeline.bat` | Windows orchestrator: snapshot → extract → manual review → generate (Story 6, feature 007). |
| `static/` | **Common pages** (`welcome.dita`, `security.dita`) and their image subfolders, copied into every publication and listed first on each ditamap, ahead of the content nav — the top-level **Week** folders for `main`, the **Grams** folder for the progress tests (feature 010). Override with `--static-root`. |
| `demo/oxygen-sample/` | **Miniature committed publication** for Oxygen template work — `sample.csv` (the source of truth), `regenerate.py`, the committed `dita/` tree, and the committed `published/` WebHelp output the design loop edits against (`theme/sync.py`). See [The sample publication](#the-sample-publication-fast-oxygen-iteration). |
| `tests/` | Standard-library `unittest` suite (Story 5). |
| `tests/fixtures/` | Tiny committed fixtures (minimal CSV, minimal/malformed GLC). |
| `specs/001-pptx-dita-migration/` | Spec, plan, research, contracts, quickstart, checklists, tasks. |

## Quickstart

```bash
python --version                   # expect 3.9+
python -c "import pptx; print(pptx.__version__)"
python -m unittest discover tests/

# Synthetic data path — no real corpus required
python scripts/mock_pptx.py --out-root mock_corpus/
python scripts/introspect_pptx.py \
    --input "mock_corpus/Instructor Week 1 Grams/Instructor Week 1 Grams.pptx" \
    --out mock_report.txt

# Real or fixture content tree
python scripts/extract_to_csv.py --input-root path/to/content --out extracted.csv
# ...review extracted.csv in Excel...
python scripts/generate_dita.py --csv extracted.csv \
                                --out dita/ \
                                --image-root path/to/content
```

Rebuilding the miniature sample publication used for Oxygen template work:

```bash
python demo/oxygen-sample/regenerate.py
```

A more detailed walkthrough lives in
[`specs/001-pptx-dita-migration/quickstart.md`](specs/001-pptx-dita-migration/quickstart.md).

## Running on the air-gapped target machine

The delivered pipeline runs on an **air-gapped Windows box with WinPython
3.9.4**. The Start-menu **WinPython interpreter** shortcut opens a Python
REPL, and you drive the pipeline by `exec()`-ing thin **wrapper scripts**
that live at the project root. `run_pipeline.bat` is *not* used here — the
REPL plus wrappers are the interface.

The repository follows the same layout: the wrappers are **committed
templates** at the repo root. Their Config blocks carry illustrative
target paths (`C:\dev\AAAC`, `Z:\dita`, …) that the operator tunes once
per machine; pipeline updates never overwrite the tuned root-level copies
— the release zip ships the wrapper templates under `wrappers\`, so an
extract-over-`ROOT\` upgrade lands them in `ROOT\wrappers\`, never on top
of `ROOT\extract.py` (etc.). See "Getting pipeline updates onto the
target".

### Cold start — every session

The WinPython shortcut opens the REPL with its working directory set to the
**interpreter install dir**, not the project. So each session starts by
changing into the project, then running the stage wrappers in order:

```python
import os
os.chdir(r"C:\dev\aaac")         # the project root on the target — raw string!
os.getcwd()                       # confirm it took

exec(open(r"snapshot.py").read())    # Stage 1 (prep, when Word sheets changed): render analysis sheets -> sibling PNGs
exec(open(r"relink.py").read())      # prep (when new Image <N>-.. files dropped in): repoint .wav-backed .glc at the image
exec(open(r"ingest.py").read())      # prep (when an incoming screenshot tree is delivered): verify names, then set APPLY=True to import + relink
exec(open(r"extract.py").read())     # Stage 3: walk source\ -> extract.csv at ROOT
#   -> open extract.csv in Excel, resolve warnings, save as UTF-8 CSV
exec(open(r"dedupe.py").read())      # optional: renumber within-week gram collisions -> extract.dedupe.csv
exec(open(r"write.py").read())       # Stage 5: generate the DITA tree -> dita\
exec(open(r"publish.py").read())     # Stage 6: HTML preview -> html\ (Oxygen is the production publisher)
```

`introspect.py` is the diagnostic wrapper — a structural report for a single
deck or the whole `source\` tree; reach for it (Stage 2) when a deck
misbehaves.

To run the four core stages in one shot instead of stage-by-stage, use the
**orchestrator** `pipeline.py`. It drives extract → dedupe → write → publish
in order and **fails fast** — if any stage returns a non-zero exit code the
run stops there and the later stages are skipped. Set `ONLY` in its Config
block to a source-folder name to scope the whole run to **one document**
(or `None` for the whole corpus), and trim its `STAGES` tuple to stop early
(e.g. drop `publish` to skip the slow DITA-OT render):

```python
exec(open(r"pipeline.py").read())    # extract -> dedupe -> write -> publish, fail-fast
```

Keep its output paths (`DITA_OUT`, `HTML_OUT`, …) in step with the
`write.py` / `publish.py` Config blocks.

- Use a **raw string** (`r"..."`) or forward slashes in `os.chdir` so the
  backslashes aren't read as escape sequences.
- Do the `os.chdir` **once, by hand** — the wrappers never chdir; their
  relative inputs/outputs (e.g. `extract.csv`) resolve against the cwd you
  set, so don't bake the chdir into them.
- Publishing must target a **mapped drive, not a `\\server\share` UNC path** —
  see [Publishing to HTML](#publishing-to-html-optional).

### After an edit — REPL ergonomics

The wrappers are built so a VS Code edit lands on the next ↑+Enter without
restarting the interpreter:

- They re-read the canonical script from disk each call
  (`runpy.run_path(path, run_name="__main__")`) — no `importlib.reload` dance.
- They bust cross-script import caches (`sys.modules.pop("extract_to_csv", …)`)
  so an edit to one canonical module is seen by the others.
- Canonical scripts exit **REPL-safely**: `if rc and not hasattr(sys, "ps1"):
  sys.exit(rc)` raises `SystemExit` only when run as a real script, never
  killing the REPL.
- To pass a new flag to a canonical script, append to `sys.argv` **in the
  wrapper** — the canonical scripts under `scripts\` are never edited
  per-target; the wrapper is the only place that knows target-specific paths
  and toggles (e.g. `--stub-wav stock.wav`).

### Project layout on the target

```text
ROOT\  (e.g. C:\dev\aaac)
├── extract.py  introspect.py  dedupe.py  write.py  publish.py  snapshot.py  relink.py  ingest.py   ← thin wrappers (committed templates)
├── pipeline.py          ← orchestrator: extract -> dedupe -> write -> publish, fail-fast (committed template)
├── stock.wav            ← committed silent stub for generate_dita.py --stub-wav
├── source\              ← the real PPTX corpus
├── reports\             ← per-deck introspect reports and scratch output
├── theme\               ← Oxygen overlays for the production publisher (e.g. the GramFrame plugin)
└── scripts\
    ├── pylib\           ← pip install --target lives here (see setup below)
    ├── vendor\          ← publish assets (GramFrame bundle, theme), resolved beside publish_html.py
    └── extract_to_csv.py  generate_dita.py  publish_html.py  …   ← canonical, unmodified
```

`theme\gramframe-oxygen\` is the drop-in overlay (plugin bundle + a `<head>`
fragment) the operator installs once into the Oxygen WebHelp template so the
**production** publish renders interactive grams, mirroring what
`publish_html.py` already does for the dev preview — see that folder's
`README.md`.

Everything below is **already wired** in `theme\pptx-transform\`, this repo's
own copy of Oxygen's stock WebHelp Responsive *tiles* template: each overlay's
payload sits inside the template folder and its `.opt` references it. Point the
transformation scenario's **Templates** tab at `pptx-transform.opt` and publish.
The per-folder install notes are for putting an overlay into a **different**
template.

| Overlay | What it does | How the template loads it |
|---|---|---|
| `theme\gramframe-oxygen\` | loads `gramframe.bundle.js`, upgrading each `gram-config` table into an interactive gram | `<head>` fragment at `webhelp.fragment.head.topic.page` |
| `theme\gram-fill-width\` | makes the gram **consume the full width its column offers** instead of rendering at the spectrogram's natural size and leaving whitespace either side | `<css>` in `<resources>` |
| `theme\gram-nav-bar\` | puts the per-gram nav links — the in-page stage jump links, `Lofar N` and `WAV N` in page order (both editions), plus the student-only `7 Questions` and instructor-only Analysis Sheet entries — into the WebHelp toolbar as a horizontal bar, and sticks that toolbar to the top of the viewport | `<css>` in `<resources>`, plus a body fragment at `webhelp.fragment.after.body.topic.page` loading `gram-nav.js` |
| `theme\oxygen-dark-mode\` | publishes every page in the template's **dark** theme and hides the light/dark picker, so the output matches the dark dev preview and offers the reader no choice | `<head>` fragment at `webhelp.fragment.head` — every page, not just topics |
| `theme\oxygen-hide-search\` | hides the useless search box in the **student** edition only, recognising that edition from the DITAVAL its scenario already passes | `<css>` in `<resources>`, plus a body fragment at `webhelp.fragment.after.header` and an `xslt/inc/` include on all four page-type extension points |
| `theme\search-in-header\` | moves the search box **into the header bar** and sizes it as an ordinary header control, instead of a full-width band costing ~120px at the top of every page | `<css>` in `<resources>`, plus a body fragment at `webhelp.fragment.after.search.input` loading `search-in-header.js` |
| `theme\oxygen-protection\` | puts a **protective marking bar top and bottom of every page**, its text supplied by a scenario parameter rather than baked into the template — so changing the marking is a local edit on the target, not a new package across the air gap | `<css>` in `<resources>`, plus body fragments at `webhelp.fragment.before.body` / `after.body` and an `xslt/inc/` include on all four page-type extension points |

Every fragment above occupies a **different** placeholder — Oxygen binds one
fragment per placeholder, so no two can share one. The three body fragments
each hold a single *empty* element that the XSLT includes fill in or drop
according to the scenario; the placeholders they use are the ones that reach
all four generated page types, which is what keeps the marking off no page.

Because the template carries **copies** rather than references, every payload is
a drift point. `tests/test_package_release.py` discovers them by filename and
holds each byte-identical to its overlay, so an overlay edited on its own can't
silently leave the template stale.

`theme\gram-index-grid.css` is not an overlay at all but a paste-in snippet for
the end of the template's own `oxygen.css`; see the comment at its head.
Unlike `scripts\vendor\` (dev/CI-only), `theme\` ships in the release zip.

This is the repository's own layout too — clone-for-clone, minus `pylib\`
(installed per-target) and the corpus.

Each wrapper prepends `scripts\pylib` (for `python-pptx`) and `scripts\` (so
the canonical modules can import each other) to `sys.path`, busts the module
caches, sets `sys.argv`, then `runpy.run_path`s the canonical script.

### Getting pipeline updates onto the target — GitHub releases

Every merge to `main` that touches a deliverable file (canonical
`scripts/*.py`, the root wrapper templates, `static/`, `theme/`, `stock.wav`,
`requirements.txt`, this README) runs the *Package release* workflow,
which publishes a GitHub release carrying `aaac-pipeline-vX.Y.Z.zip`
and a matching `.sha256` file. The zip mirrors the target layout above —
the canonical `scripts\` tree, `static\`, `theme\` and `stock.wav` at the
root, and the wrapper templates under `wrappers\` — so an update is:

1. On a connected host, download both assets from the latest release
   (far smaller than the full repository zip).
2. After the removable-media transfer, verify on the target:
   `certutil -hashfile aaac-pipeline-….zip SHA256` and compare against the
   `.sha256` file.
3. Extract over `ROOT\` (e.g. `C:\dev\aaac`), overwriting. Your tuned
   root-level wrappers, `source\`, and `reports\` are never touched — the
   archive carries the wrappers under `wrappers\`, not at the root, so the
   update lands fresh templates in `ROOT\wrappers\` and leaves your tuned
   `ROOT\extract.py` (etc.) and their Config blocks alone.
4. **When a wrapper is new or has changed** — most often a brand-new
   `pipeline.py` — copy it up out of `ROOT\wrappers\` to `ROOT\` and tune
   its Config block once. `fc ROOT\wrappers\extract.py ROOT\extract.py`
   shows whether an existing wrapper template gained anything worth
   merging; the canonical `scripts\` it drives has already updated
   underneath it either way.

#### Release versions

Releases are numbered with semantic versions and tagged
`aaac-pipeline-vX.Y.Z`; the first is **1.0.0**. (The calendar-tagged releases
before it, `v2026.11.27-86` and so on, stay on the releases page as a record.)
The number tells the receiving operator whether to act:

| Digit | How it is chosen | Meaning for the target |
| --- | --- | --- |
| Patch | the default | Cosmetic or internal. The target can stay as it is. |
| Minor | `[minor]` in a commit message or PR title | Worth transferring: new behaviour or changed rendering (a GramFrame upgrade, a template CSS/XSLT change, a new pipeline feature). |
| Major | `[major]` in a commit message or PR title | Must transfer, and the receiving procedure changed (a new Oxygen base, a renamed or removed payload file, a wrapper whose Config block must be re-tuned). |

Every commit since the previous release is scanned for the marker, and
`[major]` wins over `[minor]`. The decision is
`.github/scripts/release_version.py`.

**Reading the version off a published output.** The release stamps its
version into `theme\pptx-transform\resources\template-version.txt` inside
the zip. Oxygen copies the template's `resources\` into every publish, so any
publication built from that template carries it at
`oxygen-webhelp\template\resources\template-version.txt`, naming the
version, the tag and the source commit. The file is committed with an
`(unreleased)` placeholder, so a template copied from a working tree says so
rather than saying nothing. Record the version in the transfer record.

The unittest suite gates the publish, so a red `main` never cuts a release.
If a deliverable change ever slips through without touching one of the
watched paths, run the workflow by hand (Actions → *Package release* → *Run
workflow*). The `tests\` tree is deliberately not packaged: the tests pin a
repo-shaped layout (`sys.path` points at the repo root), so on the air-gapped
network they run from a full repository copy, not from `ROOT\`.

### First-time setup — WinPython gotchas

WinPython sits under `Program Files\` (read-only to non-admins) on an
AppLocker/WDAC-restricted box. Three traps surface before any pipeline code
runs:

- **User-site install fails silently.** `pip install python-pptx` lands in
  `%APPDATA%\Python\…`, but WinPython ships `ENABLE_USER_SITE = False`, so
  `import pptx` then raises `ModuleNotFoundError`. **Install with
  `pip install --target scripts\pylib python-pptx`** and let the wrappers put
  that dir on `sys.path`.
- **Group-policy DLL block.** A user-folder `lxml`/`Pillow` fails with
  `ImportError: DLL load failed … blocked by group policy` — AppLocker won't
  load `.pyd` binaries from user-writable folders. **Delete the user-folder
  copy** and let WinPython's own pre-trusted build take over
  (`print(etree.__file__)` should point under `Program Files\WinPython\`).
- **Pillow/NumPy mismatch.** A newer Pillow wheel hits
  `numpy.typing has no attribute 'NDArray'` against WinPython's older NumPy —
  same fix: use WinPython's bundled Pillow.

**Rule:** the air-gap wheelhouse should ship **only `python-pptx`**. Source
every binary dependency (`lxml`, `Pillow`, …) from WinPython's pre-trusted
installs, not the user-folder install.

## Stage-by-stage guide

1. **Stage 1 — Mock generation** (optional, for testing).
   `mock_pptx.py` emits a synthetic instructor PPTX with one welcome
   slide and content slides containing 15 gram placeholders each. Both
   shape-level and text-run hyperlink mechanisms are exercised. Use this
   to check the rest of the pipeline before real content is available.

2. **Stage 2 — Introspection.** `introspect_pptx.py` produces a three-section
   report (summary, per-slide, hyperlink targets) for any PPTX. Run this
   against a real instructor presentation to confirm structural
   assumptions before completing the shape-grouping function.

3. **Stage 3 — Extraction.** `extract_to_csv.py` walks the content root,
   classifies each PPTX as `main` or `progress-test-N`, parses the
   linked GLC files, and writes one CSV row per resulting DITA topic.
   The shape-grouping function (`extract_grams_from_slide`) is currently
   a documented stub; the rest of the infrastructure runs end-to-end.

   The `N` in `progress-test-N` is taken from the **single integer in the
   deck name** (`Instructor Progress Test 2 Grams` → `progress-test-2`), so
   the number is stable no matter what subset of the corpus a run covers —
   a `--only` run yields the same number as a full-corpus walk. A test deck
   whose name carries no integer (or more than one) falls back to stable
   encounter-order numbering. Because the number is the deck's own, two
   decks that claim the same integer (e.g. a `… No FR` variant of test 3)
   would both land on `progress-test-3`; keep one canonical deck per number
   in `source\`.

   For fast debug iteration on a single chapter, pass
   `--only "<Chapter Folder Name>"`. The walk is scoped to that subdir
   but the CSV's path schema stays corpus-root-relative, so
   `deduplicate_csv.py` and `generate_dita.py` can keep `--image-root`
   pointing at the corpus root without re-editing. **Don't be tempted
   to narrow `--input-root` instead** — that changes the relpath schema
   and breaks the downstream tools, one folder segment short.

   To build and review **just the main document** without first carving the
   tests out of `source\`, pass `--exclude-tests`: the walk still covers the
   whole corpus but drops every progress-test and final-assessment deck,
   emitting only the `main` publication. It composes with `--only`.

   GramFrame needs the full time + frequency coordinate system to render a
   gram, so an **image GLC-backed gram** (its inner asset a pre-rendered
   `.png`/`.jpg` embedded inline) requires its `time_end`, `bandwidth`, and
   `bandcentre` view fields. `time_end` (the time period, in seconds) is
   measured from the image's **pixel height** (scan lines) at extraction, not
   read from the `.glc` (issue #148), then multiplied by the `.glc`'s
   `update_period` — the seconds one scan line represents — where it states one
   (issue #160; absent means `1`, i.e. seconds == rows);
   `bandwidth`/`bandcentre` come from the `.glc`. A
   **`.wav`-backed gram is exempt**: it is surfaced as a plain link to its
   `.glc` (the on-PC GLC viewer renders it live, reading the `.glc` directly),
   so no GramFrame table is emitted and the view fields are never consumed — a
   blank one is fine. Extraction **fails fast** (writing the CSV first so its
   `warnings` column is inspectable, then exiting non-zero) when an **image**
   GLC gram is missing its `bandwidth` or `bandcentre` — surfacing the problem
   here rather than late and cryptically in `deduplicate_csv.py`. A blank
   `time_end` is **not** a fail-fast: because it is image-derived it follows the
   "missing assets dangle" rule — a missing image is flagged `asset file
   missing on disk`, and a present-but-unreadable image gets a non-fatal
   `gram time period unknown` warning; dropping a readable image in and
   re-running resolves it. (`.wav`-backed grams, assetless/dangling GLC rows,
   and analysis-sheet rows are exempt from all of the above.) Fix the offending
   GLC(s)/image(s) and re-run. For dev/exploration against an incomplete
   corpus, pass `--relaxed` to substitute the default `100` for each missing
   view field and complete the run; this is not for deliverable output
   (GramFrame needs the real values).

   Extraction also checks that **every referenced asset file is present on
   disk**. A row whose `png_path` names an image or `.wav` that is missing
   (e.g. an analysis sheet whose PNG never made it into `source\`) would
   otherwise dangle silently through the generator and only surface as a
   DITA-OT *"resource cannot be loaded"* error at publish. Instead, each such
   row is flagged with `asset file missing on disk` in its `warnings` column,
   and the run logs an enumerated list (`extract.log`, `CSV line N: … -> path`)
   so you can track and triage them — fix the source file, or drop the row.
   Rows that legitimately carry no asset (assetless GLC links, a gram with no
   analysis hyperlink) are exempt. This is a **warning** by default (the CSV is
   still written, honouring the "missing assets dangle, they don't crash"
   rule); pass `--strict-assets` for a focused cleanup pass that hard-fails
   (exit 1) until every referenced asset is present or its row dropped.

   A single missing *file* is distinct from a **whole missing folder**. When a
   gram's entire asset folder is gone — an author deleted the gram, so *every*
   directory its hyperlinks reference is absent on disk — the gram is not a set
   of dangling assets to flag but a removed gram: extraction **drops it from the
   CSV entirely** (a logged skip, `whole asset folder is missing`, counted in
   the extraction summary), rather than emit a topic whose every reference would
   fail at publish. The single-missing-file case above (folder still present)
   keeps being flagged, not dropped — only a wholesale-deleted folder is
   skipped.

   **Stale analysis-sheet links.** A common legacy artefact is a gram whose
   analysis-sheet hyperlink still points at an *earlier build's* folder (e.g. a
   `Working grams week 3\…` href on a deck now filed under week 4), even though
   the gram's real analysis sheet moved with it and now sits beside the gram's
   own `.glc` files. When the linked analysis image can't be found on disk,
   extraction tries to recover before flagging:
   - if the gram carries a `vessel_name` (it is real, exploitable content), it
     **looks in the gram's own Lofar folder(s)** for an analysis sheet
     (`*analysis*` / `*analaysis*`, `.png`/`.jpg`/`.jpeg`) and, if found,
     **repoints the row at that sibling** — a logged, silent recovery. If no
     sheet is found there, the row is flagged `asset file missing on disk` as
     above (nothing is silently lost);
   - if the gram has **no `vessel_name`**, it is mangled legacy content that
     can't be exploited, so the analysis sheet is **dropped entirely** (no
     analysis row, no warning) while the gram's resolved Lofar rows are kept.
   This recovery only ever fires for an analysis image that isn't on disk; a
   correctly-linked sheet is untouched, so it can't change output for grams that
   already resolve.

   The **reverse** case is the same stale link seen from the `.glc` side: when
   a gram's analysis-sheet *header* points at a stale folder, its `GramNN/`
   `.glc` files match no header by folder key and would be dropped with a
   `.glc … names folder … but no matching header on this slide` warning — the
   gram's Lofars silently lost. So before warning, extraction checks the
   `.glc`'s own on-disk folder for a sibling analysis sheet (the same
   `*analysis*` / `*analaysis*` image the recovery above would find). If one is
   there — proof this is a real gram — the `.glc` is **reconnected to the header
   carrying the same gram number** (a logged, silent recovery, no warning), and
   the mis-linked analysis sheet is then recovered from that folder by the rule
   above. Without a sibling sheet (or a matching header) the `.glc` is dropped
   and the warning stands, exactly as before.

4. **Stage 4 — Manual CSV review (technical author).** Open
   `extracted.csv` in Excel. The author should:
   - fill in any empty `vessel_name` they recognise,
   - resolve any rows whose `warnings` column is non-empty,
   - save back as UTF-8 CSV (not `.xlsx`).
   The CSV's UTF-8-with-BOM and CRLF format keeps Excel's encoding
   detection happy. The `wav_treatment` column is deprecated and
   ignored — the generator dispatches on the GLC's inner asset
   extension, no author decision is required.

5. **Stage 5 — DITA generation.** `generate_dita.py` consumes the
   signed-off CSV and writes a self-contained DITA tree: **one topic
   per gram** at `dita/<publication>/<chapter>/gram-NN/gram_NN.dita`
   (the N+1 CSV rows for the gram are merged — Analysis Sheet
   section first, then one section per Lofar in `sequence` order).
   Image-backed sections are titled `Lofar 1…N` and audio (`.wav`)
   sections `WAV 1…M`, each on its own contiguous sequence: an audio
   link resolves to no spectrogram, so numbering it off the Lofar
   counter promised a LOFAR gram the link cannot show.
   For `main`, the chapter is the **week** (feature 008): a bare-integer
   `target_chapter` of `1`…`4` becomes `dita/main/week-N/`, headed
   `Week N`, and the per-gram `NN` is the effective gram number
   (`target_gram_id` when the dedupe step renumbered a collision, else
   `gram_id`). Each week is a **sub-document**: a chapter topic at
   `dita/main/week-N/week_N.dita` that the ditamap references with the
   week's gram topicrefs nested one tier below it, so the publication
   index lists the weeks and each week's page lists its grams.
   Every referenced asset (PNG, WAV, analysis sheet) is copied beside
   the topic with a stable per-section name (`analysis.png`,
   `lofar-1.png`, `lofar-2-i.png`, ...) so each `href` in the topic
   is a bare filename — no `../` traversal. Each publication's ditamap
   is written **inside its folder** (`dita/<pub>/<pub>.ditamap` with
   folder-relative hrefs — nothing at the `dita/` root except the
   skipped report and DITAVAL profiles), so a publication
   folder is self-contained and can be opened in Oxygen as-is. Output
   is deterministic: re-running the same CSV
   produces byte-identical files (including the copied assets). If a
   referenced asset is missing on disk, the generator logs a warning
   and still emits the topic with the intended local href — dropping
   the asset in at the expected source path and re-running resolves
   the dangling reference without churning the topic XML.

   *Temporary debugging aid.* Because `main` renumbers and re-buckets grams
   (several source decks fold into one `week-N/` folder, and within-week
   collisions renumber via `target_gram_id`), a published `week-N/gram-NN` no
   longer matches the publication / week / gram number you would search for in
   the source PPTX. Each gram page can therefore carry a visible
   **instructor-only** block mapping it back: source publication, source
   chapter/deck title, original `gram_id`, the published week + gram number, and
   the analysis image's source path. It is the fast way to trace a published
   page — e.g. one whose analysis image failed to load — to the deck it came
   from. The block is **off by default**; pass `--debug-provenance` (or
   uncomment it in `write.py`) to stamp it. It is tagged `audience="-trainee"` so
   it never leaks into a student edition.

6. **Stage 6 — Build verification (Oxygen).** Build both the instructor
   profile (no audience exclusion) and the trainee profile (excluding
   `audience="-trainee"`). Vessel names should appear only in the
   instructor build; analysis topics should not appear in the trainee
   build at all.

## CSV column reference

Reviewers should not edit the identity columns
(`publication`, `chapter`, `gram_id`, `topic_type`, `sequence`,
`topic_filename`); the others are author-editable.

Because these columns are pipeline-authored, the tools treat a blank value in a
*required* identity column — `publication`, `gram_id`, `topic_type`, `sequence`,
`topic_filename` (`chapter` is empty-allowed for the progress tests) — as a
hard error rather than coercing it to empty, so a defect surfaces loudly instead
of producing a malformed topic (constitution principle VII, "Strict on
Self-Authored Data"). The view fields
(`time_end`/`bandwidth`/`bandcentre`) are **not** in this set: they only feed
the image GramFrame table, so a `.wav` row — surfaced as a `.glc` link, never a
GramFrame render — may leave them blank. `time_end` is additionally special: it
is measured from the referenced image's pixel height at extraction rather than
read from the `.glc` (issue #148) — scaled by the `.glc`'s `update_period` where
one is stated (issue #160) — so it is populated automatically for image grams
and blank when there is no measurable image. The dedup/generate view key
still uses the three to keep two grams with *different* windows from merging,
but reads them tolerantly (a blank degrades to empty, so blank-view rows simply
share a key) rather than hard-failing.

| # | Column | Editable? | Notes |
|---|---|---|---|
| 1 | `publication` | no | `main`, `progress-test-N`, or a standalone assessment (`AAAC-final-assessment`, `SSAC-final-assessment`, … — see the course-code rule below). |
| 2 | `chapter` | no | Empty for progress-test rows. |
| 3 | `gram_id` | no | Format `Gram NN`. |
| 4 | `vessel_name` | yes | Instructor-only content. |
| 5 | `topic_type` | no | `glc`, `analysis`, or `demon`. A `demon` row (issue #151) is an alternately-rendered gram view seeded by ingest; the generator renders it as the gram's leading GramFrame (before the Lofars, after the analysis sheet). |
| 6 | `sequence` | no | 1-based per gram, scoped per `topic_type`. |
| 7 | `topic_filename` | no | `gram_NN.dita`. Every row of a single gram (the demon(s), one per Lofar, plus one analysis) shares this filename; the generator merges the rows into one DITA topic per gram. |
| 8 | `display_text` | yes (rare) | Human-readable link label from the PPTX run. |
| 9 | `link_href` | yes (rare) | Raw hyperlink URI from the PPTX run; always a `.glc` in the audited corpus. |
| 10 | `glc_path` | yes | Resolved `.glc` path relative to the source folder. |
| 11 | `time_end` | yes | The gram's time period in seconds. Measured at extraction as the referenced image's **pixel height** (scan lines) × the GLC's `update_period` (seconds per scan line), **not** the GLC's `bottom_crop` (issues #148/#160). A GLC that states no `update_period` means `1`, so the value equals the pixel height — the historical case. Numeric string, blank for `.wav` rows and when the image cannot be measured. |
| 12 | `bandwidth` | yes | From GLC `bandwidth`; numeric string. Width of the frequency band. |
| 13 | `bandcentre` | yes | From GLC `bandcentre`; numeric string. Centre of the band. The frequency axis is derived from the pair: `freq_start = bandcentre − bandwidth/2`, `freq_end = bandcentre + bandwidth/2` (issue #87). Replaces the former single `freq_end` column. |
| 14 | `png_path` | yes | Asset named inside the GLC, resolved relative to the source folder. `.png`/`.jpg`/`.gif` → embedded inline; `.wav` → GLC-viewer link (the `.glc` + `.wav` pair is copied alongside the topic). |
| 15 | `wav_treatment` | yes | Deprecated; left blank. Retained only for CSV round-trip compatibility. |
| 16 | `warnings` | yes (clear after fix) | Comma-joined recoverable issues. |

Optional, additive columns are appended at the right edge and read with an
empty default, so a CSV without them behaves exactly as before:

| Column | Written by | Notes |
|---|---|---|
| `target_chapter` | extractor / author | **Feature 008/009:** for `main`, the bare-integer **week** (`1`…`4`) a gram lands in. Set automatically from a `Week N` deck title; for a **no-week** deck (e.g. Pub10, Legacy Pub 10) extraction now **even-slices** the deck's grams across the four weeks (`floor(G/4)` per week, remainder to the earliest weeks, in source order) instead of leaving it blank (feature 009). Remains author-editable. The generator expands a bare integer to heading `Week N` and folder `main/week-N/` (`main` carries no per-document tier). Empty falls back to the source `chapter`. |
| `master_png_path` | `deduplicate_csv.py` | Empty = not redirected. Non-empty = the `png_path` of the master copy this row's large duplicated asset should link to instead of copying its own. Only assets strictly over 10 MiB that genuinely duplicate another row are redirected; for `.wav` rows "genuinely duplicate" also requires identical `time_end`/`bandwidth`/`bandcentre` — two `.glc` files windowing the same recording differently are never merged, so neither student view is lost (issues #78, #87). Run `python scripts/deduplicate_csv.py --csv signed.csv --image-root source/ --out signed.dedup.csv`, then `generate_dita.py` against the `.dedup.csv`. Reverse with `python scripts/rehydrate_dita.py --dita dita/ [--gram gram-NN]`. |
| `analysis_doc_path` | extractor | **Feature 013:** path to the analysis sheet's editable Word original (`.doc`/`.docx`), relative to the source folder, or empty when the sheet only ever existed as an image. The generator copies the named file into the gram's topic folder as `analysis.doc`/`analysis.docx` and references it from nothing — it is parked there for an analyst who later has to amend the sheet. Resolved at extraction from the deck's own hyperlink where that names a Word file, otherwise by same-stem sibling probe (`.doc` before `.docx`) beside the resolved analysis image, including a sheet recovered from a Lofar folder. Author-editable and empty-allowed; a recorded file that is absent at generate time warns and continues, and because nothing links it there is no dangling href to repair. |
| `target_gram_id` | `deduplicate_csv.py` | **Feature 008/009:** empty = use `gram_id` unchanged. Non-empty = the renumbered gram number. The scheme is chosen by `deduplicate_csv.py --main-numbering` (feature 009): **`per-week`** (default) numbers each week's `main` grams as contiguous `1..k` — no gaps and restart at 1 per week, so a week reads gram 1, 2, 3 … with no holes even when its decks' native numbers are gappy or jump (issue #102); within a week the native-`Week N` deck takes the low numbers and any sliced no-week deck (Pub10) follows as the contiguous tail. **`continuous`** numbers `main` as one `1..N` sequence across the four weeks (week N starts past week N-1's maximum). Non-`main` publications always use the per-`(publication, chapter, doc)` bump-on-collision rule. `gram_id` is never mutated; the generated folder/file/title use the effective number. The gh-pages and PR-preview builds use the default `per-week`. If two distinct grams still collide on a week + number, `generate_dita.py` aborts with a per-collision error telling you to run the dedupe step. |

### Editing the CSV in Excel — what can go wrong

The intermediate CSV is written `utf-8-sig` (BOM included), CRLF
line-terminated, with `QUOTE_MINIMAL` quoting (R11). Excel can mangle
all three of those if you "Save As" instead of "Save":

- **Encoding flipped to Windows ANSI.** Excel's default
  *Save As → "CSV (Comma delimited)"* writes the file in the Windows ANSI
  code page (cp1252), not UTF-8. The readers (`generate_dita.py` and
  `deduplicate_csv.py`) **tolerate this**: they try UTF-8 first, then fall
  back to cp1252, so the convenient default save loads cleanly and you no
  longer need the awkward *"CSV (MS-DOS)"* option (which uses a different,
  OEM code page and is now best avoided — it can mangle non-ASCII glyphs
  under the cp1252 fallback). For a byte-clean round-trip that preserves the
  BOM, prefer *Save As → CSV UTF-8*. A fallback decode is noted at DEBUG
  level in `generate.log` / the dedupe log — it stays off the console,
  since the cp1252 save is a supported round-trip rather than something
  you must act on.
- **BOM stripped** if you re-save as plain CSV without `Unicode (UTF-8)`
  selected — non-ASCII vessel names no longer crash the reader (see above),
  but the byte-level round-trip invariant in `csv-schema.md` no longer holds.
- **Line endings flipped** to LF on macOS or to mixed endings in some
  cross-platform flows. `generate_dita.py` tolerates this on read, but
  the byte-level round-trip invariant in `csv-schema.md` no longer holds.
- **Leading zeros lost** if Excel auto-coerces `Gram 05` style cells.
  Stick to text-cell format for the identity columns.
- **Quoting changes** if Excel decides a free-form column needs quoting
  where the writer did not. Functionally harmless but breaks byte-level
  diffs across runs.

Mitigation: open the CSV with `Data → From Text/CSV → 65001: Unicode (UTF-8)`
and save back with the same encoding; do not edit identity columns
(`publication`, `chapter`, `gram_id`, `topic_type`, `sequence`,
`topic_filename`).

## Corpus drift the extractor handles

The legacy decks mix many authoring styles; `extract_to_csv.py` normalises
the following real patterns, each a live failure before it was handled.
(`extract_grams_from_slide` is the single grouping function both the
extractor and `introspect_pptx.py` share, so a fix here flows to both.)

- **Whitespace-padded titles** ("Battleship&nbsp;&nbsp;&nbsp;" forcing an
  in-shape line break) — whitespace runs collapse to a single space before
  splitting.
- **Vestigial overlays** — a hidden `Group 197` shape stack carries dead
  shape-level links to `file:///…` paths; header detection rejects any
  `file:///` shape link.
- **`.doc` vs `.docx` analysis sheets** — only `.doc/.docx/.png/.jpg/.jpeg`
  are accepted as shape-level header links; a `.glc` at the shape level is
  authoring residue and is skipped.
- **Folder-name grouping, not screen position** — a header pairs with its
  `.glc` candidates by **shared gram folder** in the URL
  (`…/Gram001/… ↔ …/Gram001/…`), URL-decoded and lowercased so `Gram%20001`
  and `Gram 001` collapse to one key.
- **Multi-shape-type clicks** — hyperlinks are read from every descendant
  `p:cNvPr/a:hlinkClick`, covering autoshape, picture, connector and
  graphic-frame wrappers uniformly (picture-shape clicks were previously
  invisible).
- **SmartArt-embedded links** — a gram authored as a SmartArt diagram keeps
  its hyperlinks under `ppt/diagrams/…_rels`; `_slide_diagram_hyperlinks`
  walks those parts (and diagram-to-diagram refs) and threads node text back
  into each `(text, href)`.
- **Split-run labels** — a label split across runs (`"Lofar"` + `" 2"`) is
  rejoined: a single-link paragraph returns the whole paragraph's text.
- **Duplicate integer-only links** — a second link to the same `.glc`
  labelled `"1"`/`"2"` is de-duped per href, keeping the longest label.
- **Phantom / URL-encoded paths** — when a `content_root` is supplied each
  paired `.glc` is checked on disk (missing → dropped with a WARNING), and
  hrefs are `urllib.parse.unquote`d before the lookup so `%20` matches a real
  space.
- **Trailing-letter folder suffix** — a `.glc` in `Gram_11a/` whose header is
  in `Gram_11/` is matched by retrying with the trailing `a` stripped.
- **Office lock files** — `~$Name.pptx` lock files are filtered from the walk.
- **Mixed student/instructor decks** — grams that resolve no `.glc` links are
  hidden from the per-gram view (with the count surfaced); the header-only
  rows are still emitted for downstream visibility.
- **Final-assessment routing** — a deck matching `--final-pattern` (default
  `final assessment`) routes to its own final-assessment publication instead of
  falling through to `main`.
- **Joining-assessment routing** — a deck matching `--joining-pattern` (default
  `joining`) routes to its own joining-assessment publication (the initial
  joining assessment) instead of falling through to `main`. The joining pattern
  is checked before the final and test patterns, so a deck deliberately named
  for the joining assessment never lands in those buckets. As with the other
  standalone assessments, `--exclude-tests` drops it.
- **Course-code naming for the standalone assessments** — the corpus holds one
  final assessment (and one joining assessment) *per course*, so both are named
  from the **course code** found in the deck's own name or its folder title:
  `Instructor SSAC - Final Assessment_UPDATED` → publication
  `SSAC-final-assessment`, `Instructor AAAC Final Assessment Updated` →
  `AAAC-final-assessment` (map title `AAAC Final Assessment`), and likewise
  `Instructor_SSAC_Joining Assessment` → `SSAC-joining-assessment`. Any
  separator around the code works — space, `-` or `_` — since matching only
  requires the code not be part of a longer word. The recognised
  codes are the `COURSE_CODES` tuple in `extract_to_csv.py` (`AAAC`, `SSAC`) —
  matched case-insensitively and whole-token, emitted upper-case; add a course
  by adding its code there. A deck carrying **no** recognised code keeps the
  legacy encounter-order `final-assessment-N` / `joining-assessment-N` name.
  The counter is per-run, so before this rule two coded decks extracted in
  separate `--only` runs both came out as `final-assessment-1` and collided on
  publish; the code makes each name stable and scope-independent.

### Design lessons worth keeping

- **PPTX is just a zip.** When the high-level API misses a link (it will, in
  legacy decks), drop to `zipfile` + `xml.etree.ElementTree`. A zip-grep
  diagnostic is the difference between guessing and knowing where a
  visible-but-unparsed hyperlink lives (`ppt/diagrams/_rels`,
  `ppt/embeddings`, …).
- **Surveys observe; pipelines transform.** `introspect_pptx.py` preserves
  raw structure so drift stays visible; extraction normalises (whitespace,
  vestigial overlays, duplicate links) because the CSV is a clean contract
  for downstream stages.
- **Filesystem existence is a good heuristic.** A `.glc` link to a file that
  isn't on disk is almost always authoring residue, not content — filtering
  on existence removes a surprising amount of drift cleanly.
- **Match observed quirks, don't legislate cleaner authoring.** The
  trailing-`a` fallback, integer-label dedup and split-run recovery are small
  heuristics that fit real patterns rather than demanding re-authoring.

## Running tests

The test suite is split across two layers:

### Python `unittest` — pipeline behaviour and DITA XML output

```bash
python -m unittest discover tests/
```

Standard-library `unittest` discovery, no third-party test framework.
Expected runtime: under one minute on a standard development workstation.

This layer covers `mock_pptx.py`, `introspect_pptx.py`,
`extract_to_csv.py`, the DITA shape emitted by `generate_dita.py`, the
HTML pretty-printer inside `publish_html.py`, and the publisher's
DITA-OT invocation contract (mocked at the `subprocess` boundary).

When a test fails on the air-gapped network:

1. Read the error message — the test ID names the file under test
   (e.g. `tests.test_generate_dita.GenerateDitaTests.test_glc_topic_structure`).
2. Read the per-stage log (`generate.log`, `extract.log`,
   `introspect.log`) created at the project root, which captures DEBUG
   detail from the most recent run.
3. Re-run a single test for shorter feedback:
   `python -m unittest tests.test_generate_dita.GenerateDitaTests.test_glc_topic_structure`.

`tests/test_oxygen_sample.py` is the odd one out: it regenerates
`demo/oxygen-sample/dita/` into a temp directory and byte-compares it against
the committed tree. If it fails, nothing is broken — the committed sample is
just stale. Re-run `python demo/oxygen-sample/regenerate.py` and commit the
result.

### Jest — rendered HTML output (spec 003)

```bash
npm install        # one-off, on a host with internet access
npm test
```

The Jest layer (`tests/web/`) verifies the *rendered* HTML output of
the dual-edition publish pipeline. It runs against the live `html/`
tree at the repo root, so it MUST be invoked *after* a successful
`python scripts/publish_html.py` run. The `dita/` and `html/` trees
are **not committed** — CI's web job rebuilds them from the committed
`source/` mock corpus via the full pipeline (extract → dedupe →
generate → publish) before running Jest, and the gh-pages regenerate
workflow publishes the browsable preview. Jest asserts:

- **No leakage of "instructor" content into the student edition** —
  recursive case-insensitive grep over every file and every path
  segment under `html/student/`.
- **Gram heading shape** — every student-edition gram page has a
  heading matching `/^Gram \d+$/` (no vessel name, no separator).
- **URL parity** — every path under `html/instructor/` has a
  corresponding sibling under `html/student/` and vice versa.
- **Shared landing page** — `html/index.html` exposes two
  unambiguous links to the two editions.

Output idempotency (byte-identical HTML across publish runs over an
unchanged source) is verified by the gh-pages regenerate workflow,
which publishes twice and tree-compares the results.

The Jest layer is developer-time only — it is not part of the air-
gapped runtime contract. The Python `unittest` suite remains the
canonical air-gapped test surface.

## Troubleshooting

| Symptom | Likely cause | Fix |
|---|---|---|
| `NotImplementedError: Shape grouping is not implemented yet.` | Expected pre-handover (FR-015). | Run introspection against a real instructor PPTX, answer the five questions in the stub's docstring, then implement the function. |
| `extract_to_csv.py` exits 0 with empty CSV. | `--input-root` does not contain any `.pptx`. | Verify the path; the walker is recursive. |
| CSV opens with garbled non-ASCII vessel names in Excel. | The file lost its BOM during Save As. | Re-export from Excel via *File → Save As → CSV UTF-8*. |
| `UnicodeDecodeError` when running `write.py`/`dedupe.py` after editing the CSV in Excel. | Excel's default *"CSV (Comma delimited)"* save writes Windows ANSI (cp1252), not UTF-8; older builds of the reader were strict utf-8. | Fixed: the readers now fall back to cp1252, so the **default save just works** — you no longer need the awkward *"CSV (MS-DOS)"* option, and the fallback is logged at DEBUG (no console warning). For a byte-clean round-trip, prefer *Save As → CSV UTF-8*. |
| `generate_dita.py` warns "Asset missing, href will dangle". | `png_path` (or the WAV's `link_href`) does not resolve to a file under `--image-root`. | Check the path in the CSV row, or pass a different `--image-root`. The topic is emitted with its intended local href anyway — once the asset is in place at the expected source path, re-running the generator copies it without touching the topic XML. |
| Oxygen / DITA-OT reports `[DOTX008E] The resource '…analysis-20sheet-20.png' cannot be loaded`. | The topic references an asset (here an analysis sheet PNG) that is not present in the built tree — the source file was missing at generate time, so the generator dangled the href. (`-20` is DITA-OT's rendering of the URL-escaped space `%20` in the original filename.) | Catch it upstream: `extract_to_csv.py` now flags any referenced-but-missing asset with `asset file missing on disk` in the CSV `warnings` column and an enumerated `extract.log` list, so re-run extraction and triage those rows (restore the source file, or drop the row) before publishing. To map a published `week-N/gram-NN` back to the source deck/gram it came from, regenerate with `--debug-provenance` and read the source-provenance block at the top of the gram page (off by default). |
| Every published page 404s, and the content sits one folder deeper than the links expect — e.g. `html\instructor\main\main\week-1\week_1.html` exists but `html\instructor\main\week-1\week_1.html` (the link `index.html` uses) does not. The outer folder holds only `index.html` and the CSS/resources. | A topic referenced a file **outside its publication folder**, so DITA-OT resolved the job root to the *parent* of the map's folder and mirrored that extra tier into the output — stranding `index.html` and every generated link one level above the content. The usual source was a cross-publication deduplication redirect: `deduplicate_csv.py` grouped byte-identical assets by content alone, so a gram an assessment deck reuses from the week it came from was redirected as `..\..\..\<other-pub>\…` (issue #164). One such reference nests the whole publication. | Fixed on both sides: dedupe no longer groups across publications, and the generator refuses a cross-publication redirect (copying the asset locally with a `lies outside the publication` warning) so an older CSV heals without re-running dedupe. Re-run `dedupe.py` then `write.py`, and republish. To confirm a tree is clean before publishing, check that no `href` in `dita\<pub>\` resolves outside `<pub>\`. |
| `GLC missing bandwidth` / `bandcentre` warnings in CSV. | Source GLC is missing those band elements (R6). | An **image** GLC-backed gram needs `bandwidth` / `bandcentre` for GramFrame — fix the GLC; see next row. (`time_end` is measured from the image, not the GLC — issue #148 — so a missing `bottom_crop` is no longer warned. `.wav` rows, analysis-sheet rows and dangling GLC rows are exempt.) |
| `gram time period unknown — could not read image height` warning in CSV. | The gram's image is present on disk but its pixel height couldn't be read (unrecognised/corrupt PNG/JPEG/GIF), so `time_end` is blank (issue #148). | Confirm the file is a valid image in the expected format and re-run; if the image itself is missing you'll instead see `asset file missing on disk` (drop the correct image in). This is a warning, not a fail-fast. |
| `GLC invalid update_period '…' — assumed 1 s per scan line` warning in CSV. | The GLC states an `update_period` that isn't a positive number, so the seconds-per-scan-line scaling can't be applied and extraction fell back to `1` (issue #160). | Open the `.glc` and fix the value (`<update_period>2</update_period>`), then re-run — the affected gram's `time_end` is otherwise too short by that factor. A GLC with **no** `update_period` is normal and never warns. |
| A gram's time axis reads half (or double) its true length. | The GLC carries an `update_period` other than `1` — e.g. `2`, meaning each scan line is 2 s — and the CSV predates issue #160, when `time_end` was the raw pixel height. | Re-run `extract.py` on the current code and re-generate; `time_end` is now height × `update_period`. Check `extract.log` for the `… x update_period …` INFO lines listing every scaled gram. |
| `extract_to_csv.py` exits 1: "GLC gram view field(s) missing — GramFrame cannot render". | An **image** GLC-backed gram's GLC has no band fields; GramFrame can't render without them. (`.wav`-backed grams are exempt — they link to the `.glc` and never render a GramFrame table. `time_end` is image-derived and dangles rather than failing fast.) | Fix the offending GLC(s) listed in the error so they carry `bandwidth` and `bandcentre`, then re-run. To keep exploring the toolchain against an incomplete corpus, re-run with `--relaxed` to substitute the default `100` (not for deliverable output). |
| `GLC malformed: ...` warning. | Source GLC failed `xml.etree.ElementTree.parse`. | Open the file in a text editor; usually it is truncated. The pipeline will not block on this. |
| Generator produces `skipped.txt` rows. | A GLC row's inner asset is missing or has an extension other than `.png`, `.jpg`, `.gif`, `.wav`. | Drop the asset into the expected source path and re-run, or accept the skip if the row is genuinely unusable. |

## Publishing to HTML (optional)

DITA-OT renders the generated DITA tree to HTML5 for development
sanity-checks. **Oxygen XML Author remains the production publishing
path** — the DITA-OT preview is for inspection only, and is not part of
the automated pipeline.

DITA-OT and its Java runtime are **not bundled** with this project. The
maintainer transfers the installers across the air-gap manually:

1. From an internet-connected machine, download DITA-OT 4.2.4 (or
   newer) from <https://www.dita-ot.org/download> and a matching Java
   runtime (JDK 17+).
2. Verify checksums against the project's vendor records.
3. Transfer to the air-gapped target via the approved removable-media
   procedure.
4. Unzip DITA-OT to a stable location (e.g. `C:\dita-ot-4.2.4`) and
   confirm `bin\dita.bat --version` runs.

Render the generated tree:

```bash
python scripts/publish_html.py --dita-ot /path/to/dita-ot-4.2.4
# Windows: python scripts\publish_html.py --dita-ot C:\dita-ot-4.2.4
```

`publish_html.py` (standard-library only) stages a copy of `dita/`
under `.dita-build/`, injects the DOCTYPE declarations DITA-OT needs
into any file that lacks them (and relocates a legacy root-level
ditamap into its publication folder — current trees already keep each
map at `dita/<pub>/<pub>.ditamap`), and writes HTML5 under
`html/<edition>/<ditamap-stem>/` per ditamap per edition. The staging
directory is cleaned up after each run.

Each publication's `index.html` nav is then pruned to the nodes that
own pages: DITA-OT renders the *entire* map tree on that page, which
for `main` meant every gram in the corpus on one very long page. With
each week now a top-level chapter sub-document, the main index lists
Welcome, Security, and the weeks; each week's own page lists its grams.
Branches under a link-less topichead (the flat progress tests' grams)
are kept — they appear nowhere else.

#### Staging and output on a roomy disk (full-corpus runs)

The staging copy under `.dita-build/` briefly holds a **full copy of
every referenced image** — DITA-OT resolves the bare-filename image
hrefs relative to each topic, so the assets must sit beside the staged
topics. The `html/` output then holds another copy per edition
(instructor **and** student). For the full corpus (~1,000 grams) these
copies can overwhelm a small local disk.

Both locations are configurable. Point `--staged` and `--out` at a
roomy volume such as the provided folder-share:

```bash
python scripts/publish_html.py --dita-ot /path/to/dita-ot-4.2.4 \
    --staged /mnt/share/dita-build --out /mnt/share/html
# Windows: python scripts\publish_html.py --dita-ot C:\dita-ot-4.2.4 ^
#              --staged D:\share\dita-build --out D:\share\html
```

`--staged` is a throwaway, deleted after each run (pass `--keep-staged`
to leave it in place when debugging a failed build — see below); `--out`
holds the deliverable HTML editions. Both default to the current
directory (`.dita-build/` and `html/`) when the flags are omitted.

#### Map a drive — DITA-OT cannot read `\\server\share` (UNC) paths

The "roomy volume" above must be reached through a **mapped drive
letter**, not a raw UNC path. DITA-OT — both the `publish_html.py`
preview and the Oxygen production transform — fails to resolve
`\\server\share\…` inputs: it builds a malformed `file:/server/share/…`
URI (dropping the `//server` authority) and aborts with

```text
[DOTX008E] The resource 'file:/10.159.0.118/Share/…/x.ditamap' cannot
be loaded. … Unable to set input file to job configuration
```

even though the file is present and readable. (The give-away is the
single slash after `file:` — a valid UNC URI is `file://server/share/…`.)

Map the share to a drive letter first, in the **same, non-elevated**
session you publish from:

```bat
net use Z: \\10.159.0.118\Share    REM /persistent:yes to keep it across reboots
```

Then use `Z:\…` paths everywhere — never `\\server\share\…`:

- **`publish_html.py`** — pass drive-letter paths to every directory
  flag: `--dita Z:\Out --staged Z:\dita-build --out Z:\html --dita-ot
  Z:\dita-ot-4.4`.
- **Oxygen (production publisher)** — all paths in the transformation
  scenario's **Output** and **Parameters** tabs must use absolute
  drive-letter paths (e.g. `Z:\dita-temp`, `Z:\html\…`). See
  [Configuring Oxygen transformation scenarios](#configuring-oxygen-transformation-scenarios-production-publisher)
  for the full setup, including `${cfn}` output-path templates and the
  `args.filter` parameter for the student edition.

> **Privilege gotcha:** a drive mapped in an Administrator shell is
> invisible to a non-Administrator publisher (and vice-versa). Map the
> drive and launch the publisher — Python or Oxygen — at the same
> privilege level, or the drive letter won't exist for the process and
> you will hit the same "cannot be loaded" error.

#### Debugging a failed build with `--keep-staged`

`publish_html.py` deletes the staged build tree (`--staged`) at the end
of every run, which erases the evidence exactly when a DITA-OT build
fails. Pass `--keep-staged` to leave it in place so you can inspect
what DITA-OT was actually handed — confirm the
`<stem>/<stem>.ditamap` exists and check its exact path:

```bat
python scripts\publish_html.py --dita-ot Z:\dita-ot-4.4 --staged Z:\dita-build --keep-staged
```

The tree is overwritten at the start of the next run, so a kept copy
never goes stale; delete it by hand once you are done inspecting.

### Output layout (spec 003)

Each publish run emits two parallel HTML editions plus a shared
landing page:

```text
html/
├── index.html                        ← shared landing — pick an edition
├── instructor/
│   ├── index.html                    ← publication list, instructor edition
│   ├── main/                         ← DITA-OT render with --filter=instructor.ditaval
│   ├── progress-test-1/
│   └── …                             ← one folder per ditamap
└── student/
    ├── index.html                    ← publication list, student edition
    ├── main/                         ← DITA-OT render with --filter=trainee.ditaval
    ├── progress-test-1/
    └── …
```

The instructor edition contains every vessel-name decoration,
Analysis Sheet section, and "Instructor Version" labelling; it is
produced with `dita/instructor.ditaval`, which excludes the one piece
of student-only content — the in-body 7 Questions section on each gram
page (instructors reach that image via the root-level 7 Questions nav
topic instead). The student edition is produced by a second DITA-OT
pass with `dita/trainee.ditaval` excluding every element carrying
`audience="-trainee"`. URL paths below the top-level edition segment
are identical across editions — swapping `instructor/` ↔ `student/`
in any URL reaches the same gram in the other edition.

Pre-existing `html/<publication>/` deep-link URLs from before spec
003 no longer resolve — the shared `html/index.html` is the new
authoritative entry point.

See the full recipe in
[`specs/001-pptx-dita-migration/contracts/dita-topic-schema.md`](specs/001-pptx-dita-migration/contracts/dita-topic-schema.md)
§11 and the dual-edition contracts in
[`specs/003-instructor-student-versions/contracts/`](specs/003-instructor-student-versions/contracts/).

### Common pages and the Grams nav folder (feature 010)

Oxygen renders each **direct child of a ditamap** as a header-bar tab and a
welcome-page tile, so listing grams at the root floods the nav. Every generated
ditamap lives **inside its publication folder** (`dita/<pub>/<pub>.ditamap`,
hrefs relative to that folder — no ditamap at the `dita/` root) and is shaped
per publication kind:

```text
# main — weeks pulled up to the top level
<map>
  <title>…</title>
  <topicref href="welcome.dita"/>           ← common pages, first
  <topicref href="security.dita"/>
  <topicref href="week-1/week_1.dita">      ← each week is a top-level entry
    …week 1's gram topicrefs…
  </topicref>
  <topicref href="week-2/week_2.dita"> … </topicref>
</map>

# progress tests — flat grams stay under one Grams folder
<map>
  <title>…</title>
  <topicref href="welcome.dita"/>
  <topicref href="security.dita"/>
  <topichead><topicmeta><navtitle>Grams</navtitle></topicmeta>
    …gram topicrefs…
  </topichead>
</map>
```

— so the top-level nav is **Welcome · Security · Week 1 · Week 2 · …** for
`main`, and **Welcome · Security · Grams** for each flat progress test. For
`main`, each week is a **sub-document**: a chapter topic (`week-N/week_N.dita`)
whose `<topicref>` nests the week's gram topicrefs one tier below it, so the
rendered publication lists the weeks and each week's own page lists its grams —
rather than every gram landing on one very long page. Because the weeks now sit
at the top level (with no Grams folder to park a weekless gram under), a `main`
row with no week assigned (a Pub10-style deck whose `target_chapter` an analyst
hasn't filled in) is a **fail-fast** error — fill in `target_chapter` and re-run.

The common pages come from `static/` at the repo root: top-level `*.dita`
(Welcome first, Security second, any extras alphabetical) plus their image
subfolders. `generate_dita.py` copies the whole tree into **each** publication
folder and references it by bare filename beside the in-folder ditamap — no
`../`.
Point elsewhere with `--static-root <dir>` (default `static/`); a missing folder
simply omits the pages (logged warning) rather than failing the build. Edit
`static/welcome.dita` and `static/security.dita` in Oxygen like any topic — the
committed copies are mock development content. See [`static/README.md`](static/README.md).

### Configuring Oxygen transformation scenarios (production publisher)

Oxygen publishes each ditamap independently. Set up **two** saved transformation
scenarios — one instructor, one student — then run both against every ditamap.
Using Oxygen's `${cfn}` editor variable in the output path gives each publication
its own subfolder automatically, so running the scenarios on successive ditamaps
never overwrites a previous publication's output.

#### Create the instructor scenario

1. In Oxygen's **Transformation Scenarios** pane, locate the built-in
   **DITA Map WebHelp Responsive** scenario, then **Duplicate** it (built-ins
   are read-only). Name the duplicate **AAAC Instructor**.

2. In the **Output** tab of the duplicated scenario, set:

   | Field | Value |
   |---|---|
   | Output directory | `Z:\html\instructor\${cfn}` |
   | Temporary files directory | `Z:\dita-temp\${cfn}` |

   On the **Parameters** tab, set `args.filter` to `Z:\dita\instructor.ditaval`
   — the file `generate_dita.py` writes beside `trainee.ditaval`. It strips the
   one piece of student-only content (the in-body 7 Questions section,
   `audience="student-only"`) and keeps everything else. Left blank, the
   section still reaches the HTML and is only hidden by
   `resources/student-only.css`; and a filter that has no rule for
   `student-only` makes Oxygen end every publish with *"No rule for
   audience=student-only was found in the DITAVAL file"*. Both generated
   DITAVALs name both audience tokens, so neither edition logs that.

3. On the **Templates** tab, select `theme\pptx-transform\pptx-transform.opt` —
   the project's own publishing template, which carries every overlay from
   `theme/` already wired in (GramFrame, dark mode, gram nav, protective
   marking, search visibility, corporate logo, `.glc` launcher). Both editions
   publish **dark, with no theme picker**, with **no print button** and **no
   "Generated by Oxygen" footer** (template parameters
   `webhelp.show.print.link` and `webhelp.footer.include`, both `no`; see
   `theme/oxygen-chrome-trim/README.md`). With an older template still
   installed, set those two parameters to `no` on this tab instead.

4. Leave the **Parameters** tab otherwise alone. In particular:

   - **Do not** add a scenario-level `webhelp.logo.image` override. It is
     declared in the template relative to the template folder; overriding it
     in the scenario reintroduces a machine-local absolute path into every
     published page. (Fi3ldMan calls this "the most common way to break an
     otherwise correct setup".)
   - There is **no** search-visibility parameter to set. The template works
     that out from `args.filter`, so a scenario rebuilt from scratch behaves
     correctly with no extra step.

##### Changing the protective marking

Every published page carries a marking bar top and bottom, reading
**COMMERCIALLY SENSITIVE**. It is the *same on both editions* — it describes
the material, not the audience. That default text is a **placeholder** that
proves the mechanism works; it is not a classification anyone has assigned,
so seeing it on the sample builds (including the public gh-pages copy) is
expected and not a problem. The real marking is set here, on the scenario.

To publish at a different marking, change it **on the scenario, on this
machine** — not in the template:

| Parameter | Default | Purpose |
|---|---|---|
| `webhelp.protection.text` | `COMMERCIALLY SENSITIVE` | The marking |
| `webhelp.show.protection` | `yes` | Only the literal `yes` shows the bars |
| `webhelp.protection.background.color` | *(empty)* | Empty = the fixed colour in the template; set a CSS colour to override for this export |

Type the names **exactly** as above. Oxygen accepts a parameter of any name
without complaint, and nothing reads one it does not recognise: a colour set
as, say, `wh-header-background-color` leaves the bar at the template's own
green (`#bfebb9`, pinned in `resources/protection.css`), with no warning.

Set the same values on **both** scenarios. This is deliberately a scenario
parameter and not template markup: editing the template means transferring a
whole new package across the one-way gateway, whereas a scenario parameter is a
local edit here. See `theme/oxygen-protection/README.md`.

#### Create the student scenario

5. Duplicate the **same built-in** scenario again. Name the copy **AAAC Student**.

6. In the **Output** tab, set:

   | Field | Value |
   |---|---|
   | Output directory | `Z:\html\student\${cfn}` |
   | Temporary files directory | `Z:\dita-temp\student-${cfn}` |

7. On the **Parameters** tab, add or edit:

   | Parameter | Value |
   |---|---|
   | `args.filter` | `Z:\dita\trainee.ditaval` |

   Use the absolute drive-letter path to the `trainee.ditaval` file that
   `generate_dita.py` writes at the root of its `--out` folder (i.e., one level
   above the per-publication subfolders).

   This is the **only** difference between the two scenarios. The template reads
   `args.filter` to recognise the student edition, and hides the search box
   accordingly — the trainee filter strips the searchable text, leaving grams
   that are images with no body text, so the box would only ever return "no
   results". There is deliberately no second parameter to remember: if you ever
   rebuild this scenario from the stock built-in, getting `args.filter` right is
   enough, and getting it *wrong* is obvious the moment you look at the output.

   If you change the protective marking (see the instructor scenario above), set
   the same values here too: the marking must be identical on both editions.

8. On the **Templates** tab, select the **same**
   `theme\pptx-transform\pptx-transform.opt` as the instructor scenario — there
   is no separate student template (see `theme/oxygen-hide-search/README.md`).

#### Publishing each ditamap

For every ditamap in the `dita\` tree:

1. Open the ditamap in Oxygen from the mapped drive
   (e.g. `Z:\dita\main\main.ditamap`).
2. Run **AAAC Instructor** → output lands in `Z:\html\instructor\main\`.
3. Run **AAAC Student** → output lands in `Z:\html\student\main\`.
4. Repeat for each remaining ditamap (`progress-test-1`, `progress-test-2`, …).

The `${cfn}` variable expands to the ditamap stem (`main`,
`progress-test-1`, …), so each publication's HTML lands in its own named
subfolder and later runs on a different ditamap do not overwrite it.

#### Checking a publish

Some of the template's behaviour exists only in Oxygen's output and cannot be
seen from the dev preview or the test suite, so check it after a scenario
change. From the edition's output folder:

```bash
# Protective marking: expect a hit on EVERY page, in BOTH editions.
grep -rLc wh_header_protection --include=*.html .   # lists any UNMARKED page
grep -rLc wh_footer_protection --include=*.html .

# Search box: instructor keeps it everywhere, student has it nowhere.
for page in index.html search.html welcome.html; do
  printf "%-14s hidden=%s shown=%s searchForm=%s\n" "$page" \
    "$(grep -c wh-search-hidden $page)" "$(grep -c wh-search-shown $page)" \
    "$(grep -c searchForm $page)"
done
```

Expected: no page listed by the two `grep -rL` calls; every instructor page
`hidden=0 shown=1` and every student page `hidden=1 shown=0`.

`index.html` (built from the ditamap) and `search.html` (generated by Oxygen)
are the two worth checking by eye — they carry no content of their own, so they
are where a customization that keys off page *content* silently fails.

The same marker carries `wh-edition-instructor` / `wh-edition-student`; on
an instructor gram page the 7 Questions section is present in the HTML (no
DITAVAL strips it) but hidden by `student-only.css` (issue #198).

If a page shows **`hidden=0 shown=0`**, the marker fragment never reached it at
all: that is a wiring problem in the `.opt`'s `<html-fragments>`, not a wrong
edition decision. The two are indistinguishable without the `shown` marker,
which is why it is emitted despite having no styling attached.

#### Opening WAV grams in the replay tool

A WAV gram links to its `.glc`. Opened from the mapped drive, the page turns
that link into a `glc:` link that hands the `.glc`'s full path to the legacy
replay tool, and adds a **Copy path** fallback (paste into Win+R). Each student
PC needs the `glc:` handler, which the system administrator deploys by Group
Policy — see `theme/glc-launch/README.md` (issue #199).

##### Installing the `glc:` handler by hand (whole PC)

For a PC outside Group Policy, or to check or re-install the handler on one
PC, use the two files in `theme/glc-launch/client/`. The release zip carries
them too, so on the target they are at `ROOT\theme\glc-launch\client\`:

| File | What it is |
| --- | --- |
| `glc-launch.ps1` | The handler. Decodes the `glc:` link and opens the `.glc` with whatever opens `.glc` files (the replay tool). Refuses anything that is not an existing `.glc`. |
| `glc-protocol.reg` | Registers `glc:` links for **every user of the PC** (`HKLM\SOFTWARE\Classes\glc`) to run the handler. Imported once, by the administrator. |

The handler is machine-wide because ordinary accounts on the target may have
registry editing blocked: a per-user (`HKCU`) import works only for the account
that ran it. To install:

1. Put `glc-launch.ps1` where **every** user can reach it by the same path.
   The `.reg` names `N:\legacy_config\glc-launch.ps1`; to use another
   location, edit the `.reg`'s last line in Notepad, writing every backslash
   twice (`N:\\legacy_config\\glc-launch.ps1`). A drive letter works only if
   that drive is mapped in each user's logon; a `\\server\share\...` path
   does not depend on it.
2. Log in as the **administrator** and import the `.reg`: double-click it and
   accept the warning, or in an elevated `cmd` run
   `reg import glc-protocol.reg`.
3. Check: `reg query "HKLM\SOFTWARE\Classes\glc" /s` should show a command
   ending `-File "N:\legacy_config\glc-launch.ps1" "%1"`.
4. Log in as an **ordinary user** and check the script runs: Win+R, paste
   `glc:C%3A%5Cnope.glc`, Enter. A **"Gram file not found: C:\nope.glc"** box
   means the chain works; nothing at all means the script path does not
   resolve for that user, or PowerShell's execution policy is blocking it
   (`Get-ExecutionPolicy -List`).
5. Click **WAV N** on a gram page opened from the mapped drive. The browser
   asks once (per user) whether to open Windows PowerShell; the replay tool
   then opens.

`.glc` files must open with the replay tool when double-clicked. That
association is per-user, so each user makes it once (and again after a
rebuild), as normal practice; until they do, a click shows Windows' "How do
you want to open this?" dialog — pick the replay tool there. (`assoc .glc`
reports nothing even when it works.)

A per-user entry overrides the machine-wide one. If an account imported the
older per-user `.reg`, remove that entry while logged in as that account:
`reg delete "HKCU\Software\Classes\glc" /f`.

To remove the handler: as administrator,
`reg delete "HKLM\SOFTWARE\Classes\glc" /f`, then delete the script. Do this
before a PC moves to the Group Policy route. If `.reg` files are blocked, the
`reg add` commands in `theme/glc-launch/client/TRIAL.md` work with
`HKLM\SOFTWARE\Classes` in place of `HKCU\Software\Classes`, from an
elevated `cmd`.

#### Resulting folder layout

```text
Z:\html\
├── instructor\
│   ├── main\
│   ├── progress-test-1\
│   └── progress-test-2\
└── student\
    ├── main\
    ├── progress-test-1\
    └── progress-test-2\
```

This matches the `publish_html.py` dev-preview layout
(`html/<edition>/<ditamap-stem>/`).

> **Temporary files and the mapped-drive rule.** All four directories — the
> DITA input, the DITAVAL, the temporary files, and the output — must be on a
> **mapped drive letter**, not a raw `\\server\share` UNC path. See [Map a
> drive — DITA-OT cannot read `\\server\share` (UNC) paths](#map-a-drive--dita-ot-cannot-read-serversh-unc-paths).

## The sample publication (fast Oxygen iteration)

Tuning the Oxygen Responsive WebHelp template means publishing, looking, and
publishing again — by hand, on a technical author's machine. The full corpus is
far too slow a loop for that, so `demo/oxygen-sample/` holds a **miniature
publication whose generated DITA tree is committed**: nine gram pages that still
exercise the week IA, the flat progress-test nav, the static common pages,
lofar/WAV/analysis/demon blocks, and per-week renumbering.

Open `demo/oxygen-sample/dita/main/main.ditamap` in Oxygen and publish. No
Python step is needed first — that is the whole reason the tree is committed,
and it is the one deliberate exception to "`dita/` is not committed".

One page (`main/week-1/gram-02`) carries **two demons and five lofargrams** — a
combination that appears nowhere in the corpus (grams top out at four lofars),
built specifically to stretch the template.

Rebuild it after editing `demo/oxygen-sample/sample.csv`:

```bash
python demo/oxygen-sample/regenerate.py
```

Then commit both the CSV and the regenerated tree; `tests/test_oxygen_sample.py`
fails if they are out of step. The roster, the Oxygen scenario settings and the
synthesised rows are documented in
[`demo/oxygen-sample/README.md`](demo/oxygen-sample/README.md).

### The design loop

Design work happens against the **real Oxygen output**, not the DITA-OT dev
preview. Oxygen's WebHelp chrome (`.wh_tools`, `.wh_content_area`, the tiles
welcome page) exists in no other renderer, so a rule tuned anywhere else has to
be re-verified here anyway — and the preview carries no stylesheet of its own.

`demo/oxygen-sample/published/{instructor,student}/<publication>/` is a
**committed Oxygen build** of the sample — the two `pptx-transform.xpr`
scenarios publish straight into it, each one's output folder ending in `${cfn}`
so a ditamap lands in a folder named after itself — so a design change lands as
a reviewable HTML diff. `theme/sync.py` drives the loop, and is the one command
to run after anything:

```bash
# edit a stylesheet under theme/<overlay>/resources/, then
python theme/sync.py
# hard-refresh demo/oxygen-sample/published/index.html — no republish
```

It copies each overlay payload into the wired template
(`theme/pptx-transform/`) and on into the published build's
`<edition>/<publication>/oxygen-webhelp/template/`, where Oxygen deploys the
template's own files verbatim — which is what makes the last step a refresh
rather than a rebuild. It finds those builds by looking for an
`oxygen-webhelp/template` at **any** depth under `published/`, so a change to
the publication folder layout cannot leave it silently matching nothing.
Republish from Oxygen only when the DITA changed or a `.opt` parameter
did, then run it again: it also **normalises** the per-publish stamps a fresh
publish leaves behind (the 14-digit `buildId` cache-buster on every asset href,
the sitemap's `<lastmod>`), so a republish diffs as the design change alone
rather than rewriting all thirty pages.

`theme/sync.py` is dev-host tooling and never ships in the release zip.

`published/index.html` is hand-written and sits above all four builds (two
publications × two audiences), because Oxygen publishes each ditamap
independently and generates no entry point over them. Add a card there when a
publication is added; nothing generates that list. The whole `published/` tree
is then copied verbatim to **gh-pages under `/oxygen/`** by
`regenerate-html.yml` — a copy, not a build, since the WebHelp CLI needs a
licence CI does not have. What a reviewer sees online is therefore exactly the
tree you committed: republish by hand, run `theme/sync.py`, commit, and the
push to `main` syncs it. (The DITA-OT dev preview is published separately, and
stays at `/html/`.)

New styling hooks belong in the **DITA source** — an `outputclass` the
generator emits — never in a preview-only post-processing step, so both
renderers see them.

## Known limitations

- **Shape grouping is a documented stub (FR-015).** The
  `extract_grams_from_slide` function in `extract_to_csv.py` raises
  `NotImplementedError` until the introspection report from a real
  instructor presentation answers the five questions in the stub's
  docstring. Every other piece of extractor infrastructure is fully
  implemented and tested.
- **WAV `TBD` rows are skipped, not failed (R8).** They are recorded in
  `skipped.txt`. The pipeline never infers `wav_treatment` — the
  technical author is the sole authority.
- **Output is always rebuilt from scratch.** `extract_to_csv.py`,
  `deduplicate_csv.py`, and `generate_dita.py` each clear their target
  (the output CSV, the deduped CSV, and — for the generator — each
  publication folder its CSV produces) at
  the start of a run. This verifies the target isn't locked (e.g. open
  in Excel or Oxygen) and guarantees a failed or re-pointed run can't
  leave a previous document's output behind for a later stage to
  silently consume. `deduplicate_csv.py` skips the wipe when `--out`
  rewrites `--csv` in place.
- **`generate_dita.py` rebuilds each publication it produces, and only
  those.** Every run wipes `dita/<pub>/` for each publication in its CSV
  before writing it — so a gram deleted from the PPTX disappears from the
  DITA tree rather than lingering as an orphan the regenerated ditamap no
  longer references. The publication folder is the unit because the
  ditamap is rewritten wholesale per publication: folder and map are
  rebuilt together, so the tree and its nav can never disagree.
  Publications *not* in the CSV are left untouched, which is what lets a
  suite of documents be built up in one `dita/` tree over successive
  scoped runs and published one by one.
- **Nothing wipes the whole `dita/` tree.** There is no flag for it and no
  wrapper toggle: the generator's blast radius is exactly the publication
  folders its own CSV produces. On the target `--out` is `Z:\dita`, whose
  other contents — anything the author keeps alongside the generated
  publications — belong to the operator, so clearing it outright is a
  deliberate manual act: **delete the folder by hand** before the run when
  you want a from-scratch rebuild of everything. (`generate_dita.py` used
  to take a `--clean` flag that did this; it was removed because a wipe
  that broad is too easy to carry accidentally in a tuned wrapper. Passing
  it now fails fast with argparse's `unrecognized arguments: --clean` —
  if you see that, delete the flag, and any `CLEAN_ALL` line, from your
  tuned `write.py` or `pipeline.py`.)
  Note `skipped.txt` is rewritten each run either way, so it describes
  the current run, not the accumulated tree. (A `manifest.txt` listing
  every file produced used to be written beside it; it was removed
  because nothing consumed it and, sitting at the root of a tree built
  up over several scoped runs, it described only the last one.)
- **Windows orchestrator only.** `run_pipeline.bat` is a Windows batch
  file; on POSIX systems run the Python scripts directly.
- **One third-party dependency.** Only `python-pptx` is required at
  runtime; tests use the standard library only.
