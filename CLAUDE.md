# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A defensive five-stage pipeline that migrates legacy AAAC PowerPoint instructor
decks (~15 decks, ~1,000 acoustic "grams") into DITA XML publications matching
the existing pub-9/pub-10 structure, rendered by Oxygen into per-audience
editions. The overriding design constraint: the delivered pipeline must remain
debuggable on an **air-gapped Windows network with no internet and no AI
assistance**. Every design choice (tiny single-purpose scripts, one runtime
dependency, stdlib-only tests, dual-output logging, deterministic output) flows
from that constraint.

## Commands

```bash
# Canonical test suite (air-gapped contract) — stdlib unittest, runs in <1 min
python -m unittest discover tests/

# A single test (fastest feedback loop; the test ID names the file under test)
python -m unittest tests.test_generate_dita.GenerateDitaTests.test_glc_topic_structure

# HTML-output tests (developer-time only) — REQUIRES a prior publish_html.py run
npm install          # one-off, on an internet-connected host
npm test             # Jest, asserts on the rendered html/ tree

# The pipeline (synthetic path needs no real corpus)
python scripts/mock_pptx.py --out-root mock_corpus/
python scripts/introspect_pptx.py --input "mock_corpus/Instructor Week 1 Grams/Instructor Week 1 Grams.pptx" --out mock_report.txt
python scripts/extract_to_csv.py --input-root path/to/content --out extracted.csv
# ...technical author reviews extracted.csv in Excel (UTF-8 CSV, not .xlsx)...
python scripts/generate_dita.py --csv extracted.csv --out dita/ --image-root path/to/content
python scripts/publish_html.py --dita-ot /path/to/dita-ot-4.2.4   # optional HTML preview
```

```bash
# Rebuild the committed miniature publication used for Oxygen template work
python demo/oxygen-sample/regenerate.py
```

There is no build step or linter. `run_pipeline.bat` is a Windows-only
orchestrator (extract → manual review → generate); on POSIX run the scripts
directly. **These are dev-host invocations** — the delivered air-gapped target
is driven differently; see *Operating on the air-gapped target* below.

## Operating on the air-gapped target

The **delivered** interface is neither `run_pipeline.bat` nor bare
`python scripts/script.py` (both are dev-host shapes). On the air-gapped
WinPython 3.9.4 box the operator drives the pipeline from the **WinPython
interpreter (REPL)** by `exec()`-ing the thin **wrapper scripts** at the
project root. The wrappers are **committed templates** — the repo mirrors
the target layout; only the target paths in each wrapper's Config block
are tuned per machine, and the release zip ships the wrapper templates
under `wrappers\` (not at the archive root) so an extract-over-`ROOT\`
upgrade never overwrites the operator's tuned root-level copies — the
operator copies a new/changed wrapper up out of `ROOT\wrappers\` and
tunes it once. Full detail is in
README.md — "Running on the air-gapped target machine" and "Project
layout on the target".

**Cold start, every session.** The REPL opens in the interpreter install dir,
so chdir into the project **once, by hand** (raw string for the backslashes),
then run the wrappers in order:

```python
import os
os.chdir(r"C:\dev\aaac")     # project ROOT on the target (illustrative path)
os.getcwd()                   # confirm it took

exec(open(r"snapshot.py").read())    # Stage 1 (prep, when Word sheets changed): analysis sheets -> PNGs
                                     #   (Word -> PNG only; never PNG -> Word. --sweep-wrappers
                                     #    retracts the .docx files feature 007 used to fabricate)
exec(open(r"relink.py").read())      # prep (when new Image <N>-.. files dropped in): repoint .wav-backed .glc -> image (moves .wav aside)
exec(open(r"ingest.py").read())      # prep (when an incoming screenshot tree arrives): verify names, then APPLY=True to import + relink (leaves .wav in place)
exec(open(r"extract.py").read())     # Stage 3: source\  -> extract.csv at ROOT
exec(open(r"dedupe.py").read())      # optional: renumber within-week gram collisions
exec(open(r"write.py").read())       # Stage 5: signed-off CSV -> dita\
exec(open(r"publish.py").read())     # Stage 6: HTML preview  -> html\
# introspect.py = Stage-2 diagnostic wrapper; reach for it when a deck misbehaves
# pipeline.py   = orchestrator: runs extract -> dedupe -> write -> publish in one
#                 call, fail-fast; set ONLY to scope the run to a single document
```

**Target layout** — identical to the repo's own layout; the wrappers sit one
level *above* the canonical scripts:

```text
ROOT\  (e.g. C:\dev\aaac)
├── extract.py  introspect.py  dedupe.py  write.py  publish.py  snapshot.py  relink.py  ingest.py   ← thin wrappers (set sys.argv, runpy the canonical script)
├── pipeline.py          ← orchestrator: runs the four core stages in sequence, fail-fast
├── stock.wav            ← silent stub for generate_dita.py --stub-wav
├── source\              ← the real PPTX corpus
├── reports\             ← per-deck introspect reports, scratch output
├── theme\               ← Oxygen overlays for the production publisher (GramFrame plugin: theme\gramframe-oxygen\); ships in the release zip
└── scripts\
    ├── pylib\           ← pip install --target python-pptx (WinPython sets ENABLE_USER_SITE = False)
    ├── vendor\          ← publish assets (GramFrame bundle), resolved beside publish_html.py (dev/CI-only, not shipped)
    └── extract_to_csv.py  generate_dita.py  publish_html.py  …   ← canonical, unmodified
```

- **chdir once, by hand** — the wrappers never chdir; their relative
  inputs/outputs (e.g. `extract.csv`) resolve against the cwd the operator
  sets, so don't bake the chdir into them.
- **Publish to a mapped drive, not a `\\server\share` UNC path** — DITA-OT chokes on UNC.
- Target-specific paths/toggles (e.g. `--stub-wav stock.wav`) live **only** in the
  wrapper; the canonical scripts under `scripts\` are never edited per-target.

## Architecture

The pipeline is a flat set of single-purpose canonical scripts under
`scripts/`, each one stage, fronted by the thin REPL wrappers at the repo
root. Data flows strictly forward; the only branch point is a human.

1. **`scripts/mock_pptx.py`** — synthetic instructor PPTX generator (test corpus).
2. **`scripts/introspect_pptx.py`** — structural report for a real PPTX.
3. **`scripts/extract_to_csv.py`** — walks a content tree, classifies each PPTX
   as `main` or `progress-test-N`, parses linked `.glc` files, emits one CSV
   row per resulting DITA topic.
4. **(human)** — technical author triages the CSV in Excel.
5. **`scripts/generate_dita.py`** — consumes the signed-off CSV, emits the DITA
   tree, ditamaps, DITAVAL profiles, and skipped report.
6. **`scripts/publish_html.py`** — renders DITA → HTML via DITA-OT (dev preview
   only; Oxygen is the production publisher).

`demo/oxygen-sample/` is not a pipeline stage — it is a **committed miniature
output** of stage 5, the one deliberate exception to "the `dita/` tree is not
committed". Nine gram pages (two `main` weeks plus a `progress-test-1`), one of
them carrying 2 demons and 5 lofargrams, so the Oxygen Responsive WebHelp
template can be tuned without republishing the whole corpus. It is dev-host-only
and never reaches the air-gapped target. `demo/oxygen-sample/dita/` is always
regenerable from `sample.csv` + `source/` + `demo/demon-incoming/` + `static/` +
`7_questions.png` with `--image-root` at the **repo root** (not `source/` — the
CSV's asset cells are repo-root-relative so the demon rows can reach outside the
corpus); `tests/test_oxygen_sample.py` byte-compares a fresh run against the
committed tree, so any change to the generator's XML shape means re-running
`demo/oxygen-sample/regenerate.py` and committing the result.

### The core dispatch (read this before touching the generator)

Each gram has hyperlinks; the `Lofar`-labelled ones **always** point to a `.glc`
config file, which in turn names a sibling asset. **The generator dispatches on
the GLC's inner asset extension, not on any CSV flag:**

- `.png` / `.jpg` (~82%, pre-rendered spectrogram) → embedded inline in the topic,
  titled `Lofar N`, anchored `id="lofar-N"`, classed `lofar-stage`.
- `.wav` (~18%, rendered live by the on-PC GLC viewer) → surfaced as a link to
  the `.glc`, with both the `.glc` and `.wav` copied beside the topic; titled
  `WAV N`, anchored `id="wav-N"`, classed `wav-stage`. The pair has to stay
  linked *and* both halves have to publish (issue #177), which takes two
  things: the copied `.glc`'s `data_source/filename` is **rewritten** to the
  slugified sibling the generator wrote (the corpus name it was authored with
  no longer exists in the tree), and the topic names the `.wav` in an
  unfiltered `<data name="companion-audio" href="…" format="wav">` — invisible
  in rendered output, but the only way DITA-OT/Oxygen know to copy audio whose
  name lives inside a config file they treat as opaque.

The two kinds are numbered on **independent 1..N sequences** (image, audio,
audio, image → `Lofar 1`, `WAV 1`, `WAV 2`, `Lofar 2`). An audio link is not a
Lofar — it resolves to no spectrogram — so it must never take a number off the
Lofar counter and render as `Lofar 4`, promising a LOFAR gram the link cannot
show. Both titles are **synthesised**, never taken from the CSV `display_text`:
in the audited corpus the legacy decks label *every* `.glc` hyperlink `Lofar N`,
audio ones included, so the source label cannot distinguish them.

The `wav_treatment` CSV column is **deprecated and ignored** — retained only for
round-trip compatibility. No author decision selects the treatment.

### One topic per gram

A single gram spans N+1 CSV rows (one per Lofar + one analysis sheet, plus any
demon rows) that all share a `topic_filename`. The generator **merges** them
into one `gram-NN/gram_NN.dita` topic (Analysis Sheet section first, then the
demon GramFrame(s), then one section per Lofar in `sequence` order). Every
referenced asset is copied beside the topic with a stable name (`analysis.png`,
`demon.png`, `lofar-1.png`, `lofar-2-i.png`, …) so every `href` is a bare
filename — no `../` traversal.

### The analysis sheet's Word original (feature 013)

The analysis image cannot be amended, so where the author's Word document still
exists the generator copies it beside the topic as `analysis.doc`/`analysis.docx`
— **unreferenced**. Nothing in the topic XML links it, so published output is
byte-identical and DITA-OT never carries it into `html/`; it is parked in
`dita/` for the analyst who later has to correct the sheet. The path rides an
optional right-edge `analysis_doc_path` CSV column resolved at extraction: the
deck's own hyperlink when that names a Word file, else a same-stem sibling probe
(`.doc` before `.docx`) beside the *final* analysis image, so a sheet recovered
from a Lofar folder is probed where it was recovered. Empty is normal (the newer
decks only ever had an image) and is counted, not warned, in the extract summary.

Feature 007's FR-018 reverse wrap — synthesising a `.docx` around any analysis
PNG lacking one — is **superseded and removed**, not defaulted off. It fired
exactly where no editable original existed, so it produced an uneditable picture
in a document-shaped shell and made "is there a Word document here?" mean
nothing. `snapshot_analysis_docs.py --sweep-wrappers [--apply]` retracts the
files earlier runs wrote, detecting them by full content signature (the exact
five-part zip + `AnalysisSheet` drawing name) so an author's document is never
matched. **The pipeline must never create a Word document.**

### Demon images (issue #151, feature 012)

A **demon** is an alternately-rendered gram view that **leads** the gram's page.
It is additive (never a `.wav` replacement) and carries a third `topic_type`
value, `demon`, alongside `glc` and `analysis`. Prep-time, `ingest_gram_images.py`
recognises a delivered demon image (filename with a `Demon` token, leading,
numbered like `Demon2- ...`, or after a duration prefix like `4m10s_Demon - ...`),
copies it into the source
gram folder under its original name, and writes a `demon.glc` marker cloned from
the folder's first hyperlinked `.glc` — repointed at the demon image with the
band overwritten to the fixed **0 – 40 Hz** (`bandwidth=40`, `bandcentre=20`).
`extract_to_csv.py` then scans the gram's **first resolved Lofar folder** for
`demon.glc` / `demon-2.glc` markers and emits a leading `topic_type="demon"` row
per marker; its `time_end` is the demon image's **pixel height** scaled by the
marker's `update_period` (issues #148/#160),
its band is read from the marker. The generator (`emit_gram_topic`) renders each
demon as an inline `demon-stage` GramFrame **before** the Lofars and after the
instructor-only analysis sheet, with **no audience restriction** — so in the
student editions (analysis filtered) the demon is the first block on the page.
The 0 – 40 Hz constant lives in the `demon.glc` only: extract and the generator
read it through the ordinary `bandwidth`/`bandcentre` band path with no
demon-specific frequency special-case.

### The CSV is the human-in-the-loop contract

The intermediate CSV is the handoff between automation and the technical author.
It is written **UTF-8-with-BOM (`utf-8-sig`), CRLF, `QUOTE_MINIMAL`** so Excel's
encoding detection behaves. **Identity columns** (`publication`, `chapter`,
`gram_id`, `topic_type`, `sequence`, `topic_filename`) must not be edited; the
rest are author-editable. New columns are appended at the right edge so older
CSVs read forward-compatibly (a 16-column legacy CSV reads as if the 17th cell
were empty). Full column reference and the Excel "Save As" pitfalls are in
`README.md`.

### Week-based `main` IA and renumbering (feature 008)

`main` is organised into **four week folders**, not one chapter per source deck.
Extraction parses a `Week N` token from a `main` deck's folder title and writes
the bare integer into the editable `target_chapter` column (immutable `chapter`
keeps the full title); `target_doc` is left empty so a week's grams share one
folder. Decks with no week token (Pub10) get a blank `target_chapter` for an
**analyst** to fill in. The generator expands a bare-integer effective chapter
to heading `Week N` / slug `week-N` (in `_normalise_chapter`) and emits each
week as a **top-level chapter sub-document**: a real `main/week-N/week_N.dita`
topic (`emit_main_chapter_topics`) that the main ditamap references at the
**top level of the map** (replacing the former single `Grams` folder), with the
week's gram topicrefs nested one tier below it, **sorted by effective gram
number** (CSV order interleaves decks) — so renderers give every week its own
page listing its grams in order, instead of one enormous flat page of grams.
Because the weeks are now top-level (no `Grams` folder to collect a weekless
gram under), a `main` row with no week assigned is a **fail-fast** error in
`check_main_chapter_assigned` instructing the analyst to fill in
`target_chapter`.

Because several decks now share a week, the native source gram numbers within a
week are gappy and jump across deck boundaries (e.g. the `Week N` deck's numbers
then the Pub10 slice's much higher numbers) — reading as "missing numbers"
(issue #102). `deduplicate_csv.py`'s default `--main-numbering per-week` therefore
**renumbers each week's `main` grams contiguously `1..k`** (no gaps, restart at 1
per week): per week it walks distinct grams in `(native-week deck first, source
chapter, row-order)` order — so the deck whose title carries the week's own
`Week N` token leads and any sliced no-week deck (Pub10) follows as the contiguous
tail — assigning `1..k` into the additive `target_gram_id` column (empty where
`gram_id` already equals the assigned number; `gram_id` is never mutated). The
alternative `--main-numbering continuous` numbers `main` as one `1..N` across all
weeks. Non-`main` publications keep the per-`(publication, chapter, doc)`
bump-on-collision rule. The generator derives every per-gram name from the
**effective gram number** (`target_gram_id or gram_id`); the gh-pages/PR-preview
builds use the default `per-week`. The old letter-suffix auto-disambiguation is
**gone**: an un-renumbered within-week collision is a **fail-fast** error in
`check_row_identity` instructing the operator to run the dedupe step.

### Audiences and editions (feature 004)

Per-gram exclude-audience tags ride a 17th CSV `audience` column → an
`audience="…"` attribute on the gram's **topicref** (never on the topic root) →
DITAVAL profiles the generator emits at build time. There are **two editions**
and two DITAVAL files (feature 004 originally sketched three; the
`student-own` / `student-other` split was never built): `trainee.ditaval`
excludes everything tagged `-trainee` and drives the **student** edition;
`instructor.ditaval` is its mirror and drives the **instructor** edition.
`publish_html.py` runs DITA-OT once per edition (`EDITIONS`), producing
`html/instructor/` and `html/student/` plus a shared `html/index.html`, and the
two Oxygen scenarios in `pptx-transform.xpr` are the same pair. Audience
consistency across a gram's rows is enforced fail-fast in the generator.

### Static common pages and the publication nav (feature 010)

Oxygen's webhelp renders every **direct child of a ditamap** as both a
header-bar tab and a welcome-page tile, so a flat list of grams floods the nav.
The generator therefore shapes every ditamap:

- **Each ditamap lives inside its publication folder** —
  `dita/<pub>/<pub>.ditamap`, never at the `dita/` root — so every href is
  folder-relative and the publication folder is self-contained: open it in
  Oxygen and publish, no path rewriting. `publish_html.py`'s stager copies this
  shape straight through (it still relocates a legacy root-level map and strips
  its `<pub>/` href prefix, for older trees).
- **The content nav differs by publication kind.** For `main`, each per-week
  **chapter sub-document topicref** sits at the **top level** of the map (one
  top-level entry per week, `Week 1` … `Week 4`), with its gram topicrefs one
  tier below — there is no `Grams` folder. For the progress tests (no week
  tier) the gram topicrefs are still **demoted** under a single `<topichead>`
  (navtitle `Grams`) — one nav entry instead of N.
- **Common static pages** (`welcome.dita`, `security.dita`, then any further
  top-level `*.dita` alphabetically) are prepended as the first topicrefs, so
  `main` opens **Welcome · Security · Week 1 · Week 2 · …** and each progress
  test opens **Welcome · Security · Grams**.

The pages live in `static/` at the repo root (`--static-root`, default
`static/`): top-level `*.dita` plus their image subfolders. The generator
**copies the whole tree into each publication folder** and references it by
bare filename beside the in-folder ditamap (matching the
self-contained-publication, no-`../` invariant). A missing
`static/` degrades gracefully (warn, no pages) per the dangling-asset rule.
Per-publication duplication is intentional: Oxygen publishes each ditamap
independently, so each must be self-contained.

### Theme work and the design loop (`theme/`)

The **design surface is the real Oxygen output**, not the DITA-OT dev preview:
the preview carries no stylesheet at all any more (the Operator Console v2 dark
theme it used to inject is gone — the deliberate choice is to stay close to
stock Oxygen Responsive WebHelp, so the next Oxygen template upgrade stays
cheap). Overlay styling therefore targets Oxygen's own chrome, and lives in
per-concern overlay folders (`theme/gram-nav-bar/`, `theme/gram-fill-width/`,
`theme/oxygen-hide-search/`, `theme/search-in-header/`,
`theme/oxygen-dark-mode/`, `theme/oxygen-protection/`,
`theme/oxygen-student-only/`, `theme/oxygen-chrome-trim/`,
`theme/oxygen-logo/`, `theme/glc-launch/`,
`theme/gramframe-oxygen/`), each a `README.md` plus its payload.
`theme/pptx-transform/` is the **wired template** carrying a byte-identical copy
of every payload; `tests/test_package_release.py` enforces that.

`theme/sync.py` (dev-host only; the packager skips `theme/*.py`) is the loop —
run it with no arguments after any change. It copies overlay payloads into the
template and on into the deployed `oxygen-webhelp/template/` of each committed
build under `demo/oxygen-sample/published/`, so a CSS/JS edit is live on a hard
refresh with **no republish**; and it normalises the per-publish `buildId` and
sitemap `<lastmod>` stamps a fresh Oxygen publish leaves there, so the committed
diff shows the design change and nothing else. The two `pptx-transform.xpr`
scenarios publish straight into `published/` (`${pd}`-relative, so any clone
works); republish only when the DITA or a `.opt` parameter changed.

Keep every new styling hook in the **DITA source** (an `outputclass` the
generator emits), never in a publish-time HTML rewrite — the topic body DOM is
shared by both renderers, the page chrome is not.

### The Oxygen publishing template (issues #175, #178)

Two of the overlays above carry XSLT rather than only CSS, and they share one
mechanism. (`theme/sync.py` propagates their payloads like any other; the
`.opt` wiring below is the part it cannot do for you.)

Two things are decided at **build time**, not inferred from page content:

- **The protective marking** (`webhelp.show.protection`,
  `webhelp.protection.text`, `webhelp.protection.background.color`) — a bar top
  and bottom of every page, the same text and colour in both editions. These
  *are* scenario parameters, and the template ships working defaults. The
  default text, `COMMERCIALLY SENSITIVE`, is a **placeholder** — it exercises
  the mechanism, it is not a classification anyone has assigned. Its presence
  on the public gh-pages copy of the sample builds (and on the sanitised
  corpus generally) is expected and is **not an issue** to raise; the real
  marking is set on the target's scenarios at publish time.
- **Search-box visibility** — hidden in the student edition, shown in the
  instructor's. Derived from **`args.filter`**, by opening the DITAVAL and
  asking whether it excludes `audience="-trainee"`. There is **no parameter of
  our own**, by design (see below).

Both work the same way: a fragment file holds **one empty placeholder element**,
an XSLT include matches it in `mode="copy_template"` and fills it or drops it.
The fragments bind to `webhelp.fragment.before.body` / `after.body` /
`after.header` — the placeholders that reach **all four** page types — and all
four page-type XSLT extension points import both includes. `oxyf:getParameter`
can read DITA-OT's own properties, not just the template's, because Oxygen's
`whr-create-props-file` serialises *every* Ant property of the build.

Three rules follow, all learned the hard way:

- **Never infer the edition from page content.** The `.gf-persistent` marker
  `generate_dita.py` stamps exists only on pages built from a **topic**.
  `index.html` is built from the ditamap and `search.html` is generated by
  Oxygen, so neither carries it in *either* edition — which is exactly how the
  instructor lost the search box on the tiles landing page (#178).
- **Don't add a scenario parameter whose absence fails silently.** Operators
  rebuild scenarios from the stock built-in; anything they must remember to
  re-add, they will eventually forget. A `webhelp.show.search` parameter was
  tried and rejected on exactly this ground — forgetting it yields a student
  edition with a dead search box and no complaint, whereas forgetting
  `args.filter` yields a student build full of instructor content. Derive from
  the setting they cannot omit. Parameters are fine where a *default* is
  correct and the override is optional, as the marking's are.
- **Test what a file does, not what it is called.** Matching the DITAVAL
  *filename* `trainee.ditaval` was tried and failed in a real publish: DITA-OT's
  preprocess merges the filter into `<temp>/ditaot.generated.ditaval`
  (`MergeDitavalModule`), and Oxygen's Filters tab generates its own name, so by
  page-generation time the name is not ours. Opening the DITAVAL and asking
  whether it excludes `audience="-trainee"` is immune to both.
- **Make an Oxygen-only mechanism visible in its output.** The search flag is
  emitted on *both* editions (`wh-search-hidden` / `wh-search-shown`), though
  only the first has a CSS rule. Nothing here can be exercised without a real
  Oxygen publish, so a marker that is simply absent cannot distinguish "the
  fragment never arrived" from "the test said no" — which is what made the
  first failure slow to diagnose. Leave a trace that can be grepped.
- **Anything that might change per export belongs in a scenario parameter, not
  in the template.** The target is behind a one-way air-gap gateway: editing
  CSS/XSLT/page layouts/`.opt` costs a full package re-transfer, while a
  scenario parameter is a local edit on the target. The two rules above bound
  this one — it is an argument for the *marking* being a parameter, not a
  licence to make every behaviour one.

Do **not** fork the stock `page-templates/wt_*.html` layouts to host new
placeholders (Fi3ldMan does; it means re-diffing them against stock on every
Oxygen upgrade). The fragment points above cover every page type without a fork.

The WebHelp CLI needs a licence key this project does not have, so **the
publish cannot be verified locally** — it is a manual Oxygen run. The
cross-file wiring guard in `test_package_release.py` is what stands between an
edit and that run.

### Release versions

`package-release.yml` tags each release `aaac-pipeline-vX.Y.Z`
(`.github/scripts/release_version.py`): patch by default, `[minor]` or
`[major]` in any commit message (a PR title will do) since the previous tag
bumps that digit. Use `[minor]` for anything worth re-transferring (rendering,
behaviour, a GramFrame upgrade) and `[major]` when the receiving procedure
changes. The packager stamps the version into the archive's copy of
`theme/pptx-transform/resources/template-version.txt`, which Oxygen carries
into every publish; the committed file is an `(unreleased)` placeholder and is
never rewritten in the tree. Full detail: README.md, "Release versions".

### Upgrading the vendored GramFrame bundle

GramFrame (`DeepBlueCLtd/GramFrame`) is the gram viewer. Its bundle is
**committed and pinned**, never downloaded at package time, because the
release zip has to be deterministic and the bundle has to be one the test
suite has run against. The tag is recorded in each copy's `VERSION`, and
every copy must be byte-identical (`tests/test_package_release.py`):
`theme/gramframe-oxygen/resources/` (master), `scripts/vendor/gramframe/`,
`presentation/assets/embeds/`, then `theme/pptx-transform/resources/` and the
four `demo/oxygen-sample/published/**` builds via `theme/sync.py`.
Full detail: `theme/gramframe-oxygen/README.md` — "Bumping GramFrame".

**Do not edit the bundle or `VERSION` by hand.** The bump is always:

```bash
python .github/scripts/update_gramframe.py --check   # exit 1 = stale
python .github/scripts/update_gramframe.py           # fetch zip, write every vendored copy + VERSION
python theme/sync.py                                 # -> template + committed sample builds
python -m unittest discover tests/
```

Commit all the resulting files (normally 16: a bundle and a `VERSION` in each
of 8 places) as `Upgrade GramFrame to vX.Y.Z`, then open a PR. **Merging that
PR is the template release**: it touches `theme/**`, so `package-release.yml`
cuts a new `aaac-pipeline-vX.Y.Z` zip with the bundle in it. Put `[minor]`
in the PR title: a new GramFrame changes what a gram page renders. Nothing else needs
doing, and no release is created by hand. That workflow also runs `--check`
and **refuses to release a stale pin** (issue #181), so an upstream GramFrame
release blocks every later template release until the bump is merged.
`bump-gramframe.yml` runs the same sequence every Monday (or via *Run
workflow*) and opens a PR on `bump/gramframe`. Check for that PR before
opening another one.

**Release lookup.** The script asks the releases API for the latest
release first. If the API refuses (a Claude Code cloud session is scoped to
this repo, so it gets a 403), it reads the tag from the redirect that
`https://github.com/DeepBlueCLtd/GramFrame/releases/latest/download/…` gives.
That is the same "latest" (formal releases only), and the zip URL is built by
the `gramframe-<version>.zip` naming convention. So the commands above work
unchanged in a cloud session, and it prints "latest tag … read from the
download redirect" when it took this route. Only when **both** lookups fail
does `--check` print "could not reach …" and exit 0. Treat that as *unknown*,
not *current*. The lookup logic is covered by `tests/test_update_gramframe.py`.

**Review the bump; a passing suite isn't enough.** The suite treats the
bundle as opaque, but the theme overlays override GramFrame's own DOM:
`theme/gram-fill-width/` overrides the inline sizes on
`.gram-frame-container` / `svg.gram-frame-svg`, and
`tests/test_theme_gram_fill_width.py` hard-codes the bundle's z-index
ceiling. Before merging, diff the upstream source between the old and new
tags. A shallow clone is enough: `git log` / `git diff vOLD..vNEW -- src`,
looking for z-index, inline width/height, and the two class names above. List
the upstream changes in the PR body, and open a gram page in the committed
sample build to check it visually. GramFrame is the renderer, so a bump is a
visual change.

## Invariants to preserve

- **Determinism / idempotency.** Re-running the same CSV produces byte-identical
  output, *including copied binary assets*. Two consecutive publish runs over an
  unchanged source yield byte-identical HTML in every edition. Do not introduce
  timestamps, hash-seeded ordering, or nondeterministic iteration.
- **Minimal, justified dependencies.** The runtime baseline is `python-pptx`
  (pinned `~= 1.0`) — there is no fixed cap, but each added dependency must earn
  its place against the cost of air-gap transfer and added fragility, and should
  prefer a prep-time/optional, gracefully-degrading use over the runtime path
  (as Pillow's defensively-imported trim step does). Tests use the **standard
  library only**. Adding a dependency is a deliberate, PR-justified decision —
  the target is an air-gapped wheelhouse install.
- **Python 3.9 floor.** The air-gapped target is WinPython 3.9.4.0. Use
  `from __future__ import annotations` (type hints evaluate as strings); avoid
  3.10+ syntax and stdlib APIs. Watch for 3.9 gotchas (e.g. `Path.write_text`
  has no `newline` kwarg).
- **Missing assets dangle, they don't crash.** If a referenced asset is absent,
  the generator logs a warning and still emits the topic with its intended local
  href; dropping the asset in and re-running resolves it without churning the XML.
- **Strict on our own data; forgiving only at the boundary (constitution VII).**
  Be ruthless with data the pipeline produces and forbids editing — the CSV
  *identity* columns (`publication`, `gram_id`, `topic_type`, `sequence`,
  `topic_filename`). A blank one hard-fails at the point of use via
  `require_field` → `PipelineDataError`, never a silent `.get(field, "")`
  coercion. This is the *complement* of the rule above, not a contradiction:
  missing external assets still dangle (Zone C) and uncertain *author* cells are
  still warned-and-deferred per Human-in-the-Loop (Zone B); only our own
  malformed data crashes. Schema-`Empty allowed?=yes` columns (`chapter` on a
  test, `vessel_name`, …) stay forgiving — don't pass them to `require_field`.
  The view fields `time_end`/`bandwidth`/`bandcentre` are **forgiving**: they
  only feed the image GramFrame table, so a `.wav` row (surfaced as a `.glc`
  link, never a GramFrame render) may leave them blank without error, and the
  dedup/generate view key reads them tolerantly (a blank degrades to `""`).
  `time_end` (the gram's time period, in seconds) is **not** taken from the
  `.glc`'s crop values at all: it is the referenced image's **pixel height** in
  scan lines, measured from the file on disk at extraction, multiplied by the
  GLC's `update_period` — the seconds one scan line represents (issues
  #148/#160). Nearly every GLC omits `update_period` or states `1` (so seconds
  == rows), but some carry `2`, and those grams are twice as long as their pixel
  height; an absent value silently means `1`, a present-but-unusable one falls
  back to `1` with a `GLC invalid update_period` row warning. The GLC's
  `bottom_crop` is ignored (many valid image GLCs omit it, which used to raise a
  spurious "invalid GLC" warning). Because it is now image-derived, a blank
  `time_end` is an asset problem that **dangles** (missing image → `ASSET_MISSING`
  flag; present-but-unreadable image → a `time period unknown` warning), never a
  fail-fast — only the GLC-authored `bandwidth`/`bandcentre` remain in the
  extract-time strict gate.
- **Dual logging.** Stages write a DEBUG log at the repo root
  (`generate.log`, `extract.log`, `introspect.log`) alongside console output —
  the primary debugging surface on the air-gapped network.

## Testing layers

- **`tests/` (unittest)** is the canonical, air-gapped test surface covering all
  five scripts plus the DITA shape and the publisher's DITA-OT contract (mocked
  at the `subprocess` boundary).
- **`tests/web/` (Jest)** is developer-time only and asserts on the *rendered*
  `html/` tree — so it must run *after* a successful `publish_html.py`. It checks
  no instructor-content leakage into student editions, gram-heading shape, and
  URL parity across editions. The `dita/` and `html/` trees are **not
  committed**: CI's web job rebuilds both from `source/` via the full pipeline
  before running Jest (plus the dita↔html image-presence cross-checks), and the
  gh-pages regenerate workflow double-publishes and tree-compares to enforce
  the byte-determinism invariant.

## Known stub

`extract_grams_from_slide` in `extract_to_csv.py` is a documented stub that
raises `NotImplementedError`. It stays stubbed until an introspection report
from a *real* instructor deck answers the five questions in its docstring. All
other extractor infrastructure is implemented and tested.

## Spec-driven workflow

This repo uses Spec Kit. Each feature lives under `specs/NNN-name/` with
`spec.md`, `plan.md`, `research.md`, `data-model.md`, `quickstart.md`,
`contracts/`, `checklists/`, and `tasks.md`. The project constitution is at
`.specify/memory/constitution.md`. When starting non-trivial work, read the
relevant feature's `spec.md` and `plan.md` first — the contracts under
`contracts/` are the authoritative schemas (CSV, DITA topic, GLC, ditaval).

<!-- SPECKIT START -->
For additional context about technologies to be used, project structure,
shell commands, and other important information, read the current plan:
[specs/011-import-gram-images/plan.md](specs/011-import-gram-images/plan.md)
<!-- SPECKIT END -->
