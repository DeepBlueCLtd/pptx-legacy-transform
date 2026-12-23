# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

Publishing for the AAAC acoustic-training course. `dita/` is a **committed**
DITA tree (six publications: `main` in four weeks, `progress-test-1…4`,
`final-assessment-1`, ~1,000 grams) rendered by Oxygen into an instructor and
a student edition through the publishing template in `theme/pptx-transform/`.
The overriding design constraint: everything delivered must stay maintainable
on an **air-gapped Windows network with no internet and no AI assistance** —
Oxygen is the production publisher, per-export settings are scenario
parameters, and the only code is small, stdlib-only dev-host tooling.

**The PPTX → CSV → DITA generator is retired.** The DITA was produced by a
five-stage Python pipeline from legacy PowerPoint decks; that pipeline, its
tests, its REPL wrappers and the `source/` PPTX corpus live only at the git
tag **`generator-final`**. Do not reintroduce them on `main`
(`tests/test_air_gapped_readiness.py` checks). `specs/` describes the
generator's design and remains the reference for *why* the DITA is shaped as
it is. The DITA is now edited directly.

## Documentation

Update the documentation in the same pull request as any change it describes.
`docs/updating-docs.md` lists which documents to check for each kind of
change, and which are historical records to leave alone. If none needs
changing, say so in the pull request.

Fill in the pull request template, `.github/pull_request_template.md`. Include
images of any new or changed feature: `docs/updating-docs.md` says how.

## Commands

```bash
# Canonical test suite — stdlib unittest, no install step, runs in <1 min
python -m unittest discover tests/

# HTML-output tests (developer-time only) — REQUIRES a prior publish_html.py run
npm install          # one-off, on an internet-connected host
npm test             # Jest, asserts on the rendered html/ tree

# DITA-OT HTML preview of the committed dita/ (dev only; Oxygen is production)
python scripts/publish_html.py --dita-ot /path/to/dita-ot-4.2.4

# After any theme/pptx-transform edit: propagate into the committed builds
python theme/sync.py
```

There is no build step or linter.

## The DITA

What the tree looks like (the generator's design, preserved by hand edits):

- **Self-contained publications.** `dita/<pub>/<pub>.ditamap` lives inside its
  publication folder with its own copy of the common pages from `static/`;
  every href is folder-relative, never `../`. Oxygen publishes each ditamap
  independently, so the duplication is intentional — an edit to a common page
  goes into `static/` *and* each `dita/<pub>/` copy.
- **One topic per gram**, `gram-NN/gram_NN.dita`: Analysis Sheet section first
  (instructor-only), then any demon GramFrame(s), then one section per Lofar.
  Every asset sits beside the topic under a stable name (`analysis.png`,
  `demon.png`, `lofar-1.png`, …). An `analysis.doc(x)` beside a topic is the
  author's Word original, **deliberately unreferenced**; never create a Word
  document.
- **Image vs audio Lofars.** An image-backed Lofar is an inline GramFrame
  (`<table outputclass="gram-config">`, titled `Lofar N`, `id="lofar-N"`,
  `lofar-stage`). An audio-backed one is a link to its `.glc` (`WAV N`,
  `id="wav-N"`, `wav-stage`) with `.glc` + `.wav` beside the topic, the `.glc`'s
  `data_source/filename` naming that sibling, and the `.wav` named in an
  unfiltered `<data name="companion-audio" href="…" format="wav">` so publishers
  copy it (issue #177). The two kinds number **independently**; an audio link
  must never be titled `Lofar N`.
- **Nav.** `main`: Welcome · Security · Week 1…4 at the top level, each week a
  chapter topic (`week-N/week_N.dita`) nesting its grams in gram-number order.
  Progress tests: Welcome · Security · one `Grams` topichead.
- **Audiences.** Instructor-only content: `audience="-trainee"` (on topicrefs
  and elements, never the topic root). Student-only (the in-body 7 Questions
  section, `outputclass="seven-questions"`): `audience="student-only"`.
  `dita/trainee.ditaval` drives the student edition, `dita/instructor.ditaval`
  the instructor; each names **both** tokens (the other as `include`) so no
  publish logs DITA-OT's "No rule for audience=…".
- **Styling hooks live in the DITA** as an `outputclass`, never in a
  publish-time HTML rewrite — the topic DOM is shared by both renderers.

`demo/oxygen-sample/dita/` is a nine-page miniature of the same shape (one page
with 2 demons + 5 lofars) for fast Oxygen template iteration; it is committed
DITA too, maintained by hand.

### Theme work and the design loop (`theme/`)

The **design surface is the real Oxygen output**, not the DITA-OT dev preview:
the preview carries no stylesheet at all any more (the Operator Console v2 dark
theme it used to inject is gone — the deliberate choice is to stay close to
stock Oxygen Responsive WebHelp, so the next Oxygen template upgrade stays
cheap). Customisations therefore target Oxygen's own chrome, and live
**only** in `theme/pptx-transform/`, the publishing template both scenarios
use: edit its `resources/`, `xslt/`, `page-templates-fragments/` and `.opt`
in place. Each concern's rationale and Oxygen lessons are in
`theme/pptx-transform/docs/<concern>.md` (gramframe-oxygen, gram-fill-width,
gram-nav-bar, search-in-header, oxygen-hide-search, oxygen-dark-mode,
oxygen-protection, oxygen-student-only, oxygen-chrome-trim, oxygen-logo,
glc-launch); Oxygen never deploys `docs/`. The `.glc` handler's per-PC
install files are `theme/glc-client/`, outside the template because they go
on student PCs, not into a build. There used to be a per-concern overlay
folder beside the template for each of these, copied in by `sync.py`; issue
#195 removed them once no target was found publishing with any other
template (Fi3ldMan's Pubs 5/9/10 have their own copy in that repo). Do not
reintroduce them.

`theme/sync.py` (dev-host only; the packager skips `theme/*.py`) is the loop —
run it with no arguments after any change. It copies the template's files into
the deployed `oxygen-webhelp/template/` of each committed
build under `published/` (every publication) and `demo/oxygen-sample/published/`
(the sample), so a CSS/JS edit is live on a hard
refresh with **no republish**; and it normalises the per-publish `buildId` and
sitemap `<lastmod>` stamps a fresh Oxygen publish leaves there, so the committed
diff shows the design change and nothing else. The two `pptx-transform.xpr`
scenarios publish to `${cfd}/../../published/<edition>/${cfn}` — the
`published/` beside the ditamap's `dita/` tree, so any clone works; republish only when the DITA or a `.opt` parameter changed.

Keep every new styling hook in the **DITA source** (an `outputclass` on the
element), never in a publish-time HTML rewrite — the topic body DOM is
shared by both renderers, the page chrome is not.

### The Oxygen publishing template (issues #175, #178)

Two of the concerns above carry XSLT rather than only CSS, and they share one
mechanism. (`theme/sync.py` propagates their files like any other; the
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
  every topic carries exists only on pages built from a **topic**.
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
`theme/pptx-transform/resources/` (master), `scripts/vendor/gramframe/`,
`presentation/assets/embeds/`, then the
committed Oxygen builds under `published/` and `demo/oxygen-sample/published/`
via `theme/sync.py`.
Full detail: `theme/pptx-transform/docs/gramframe-oxygen.md` — "Bumping GramFrame".

**Do not edit the bundle or `VERSION` by hand.** The bump is always:

```bash
python .github/scripts/update_gramframe.py --check   # exit 1 = stale
python .github/scripts/update_gramframe.py           # fetch zip, write every vendored copy + VERSION
python theme/sync.py                                 # -> committed Oxygen builds
python -m unittest discover tests/
```

Commit all the resulting files (a bundle and a `VERSION` in each vendored
copy and each committed build) as `Upgrade GramFrame to vX.Y.Z`, then open a PR. **Merging that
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
bundle as opaque, but the template overrides GramFrame's own DOM:
`resources/gram-fill-width.css` overrides the inline sizes on
`.gram-frame-container` / `svg.gram-frame-svg`, and
`tests/test_theme_gram_fill_width.py` hard-codes the bundle's z-index
ceiling. Before merging, diff the upstream source between the old and new
tags. A shallow clone is enough: `git log` / `git diff vOLD..vNEW -- src`,
looking for z-index, inline width/height, and the two class names above. List
the upstream changes in the PR body, and open a gram page in the committed
sample build to check it visually. GramFrame is the renderer, so a bump is a
visual change.
## Invariants to preserve

- **Determinism.** Two consecutive `publish_html.py` runs over an unchanged
  `dita/` yield byte-identical HTML in every edition (the gh-pages workflow
  double-publishes and tree-compares). The release zip is byte-identical when
  re-packaged. Do not introduce timestamps or nondeterministic ordering.
- **Committed bytes are the bytes.** `dita/**` and `demo/oxygen-sample/dita/**`
  are `-text` in `.gitattributes`; keep LF and don't let tooling reformat them.
- **Stdlib only, Python 3.9 floor.** All Python here is dev-host/CI tooling
  and nothing Python ships, but it stays standard-library only and 3.9-safe
  (`from __future__ import annotations`; no 3.10+ syntax or APIs).
- **The release carries no Python and no DITA** — `theme/`, `static/`,
  `README.md` only (`.github/scripts/package_release.py`). The target's DITA
  is its own.

## Testing layers

- **`tests/` (unittest)** — release packaging and the template's cross-file
  wiring (`test_package_release.py`, the guard between an edit and a manual
  Oxygen run), the template's CSS contracts, GramFrame/release scripts, and
  `publish_html.py`'s DITA-OT contract (mocked at `subprocess`), including
  that every topicref in the committed `dita/` resolves.
- **`tests/web/` (Jest)** — developer-time only; asserts on the *rendered*
  `html/` tree (no instructor leakage into the student edition, gram heading
  shape, URL parity across editions). CI's web job renders `html/` from the
  committed `dita/` first. `html/` is never committed.

## Spec-driven workflow

This repo uses Spec Kit (`specs/NNN-name/`, constitution at
`.specify/memory/constitution.md`). Specs 001–013 describe the retired
generator; read them for the rationale behind the DITA's shape. New
publishing work should start a new spec.
