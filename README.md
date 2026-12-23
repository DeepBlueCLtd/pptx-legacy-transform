# pptx-legacy-transform

Publishing for the AAAC acoustic-training course: a committed DITA tree of
instructor and student editions (`dita/`), and the Oxygen Responsive WebHelp
template that renders it (`theme/pptx-transform/`). The publishing setup is
built to stay maintainable on an **air-gapped Windows network with no
internet and no AI assistance**: Oxygen is the production publisher, the
template is parameterised so that per-export settings are local scenario
edits, and the only code is small, stdlib-only dev-host tooling.

## Project context

The DITA was produced from ~15 legacy AAAC PowerPoint instructor decks
(~1,000 acoustic "grams") by a five-stage PPTX → CSV → DITA pipeline. That
migration is done, and **the generator is retired**: the project now works on
the DITA itself and on publishing it. The pipeline, its tests, its REPL
wrappers and the `source/` PPTX corpus it read are preserved at the git tag
**`generator-final`** (`git checkout generator-final`), together with the
specs under `specs/` that describe it.

What the DITA looks like is still the generator's design, and still matters
when editing it by hand:

- **One topic per gram** — `dita/<pub>/…/gram-NN/gram_NN.dita`, with every
  asset it references copied beside it under a stable name (`analysis.png`,
  `demon.png`, `lofar-1.png`, …) so every `href` is a bare filename.
- **Image vs audio grams.** An image-backed Lofar is an inline GramFrame
  (`Lofar N`, `lofar-stage`). An audio-backed one is a link to its `.glc`
  (`WAV N`, `wav-stage`), with the `.glc` and `.wav` beside the topic and
  the `.wav` named in an unfiltered `<data name="companion-audio">` so the
  publisher carries it out. The two are numbered independently.
- **Audiences.** Instructor-only content carries `audience="-trainee"`;
  student-only content (the in-body 7 Questions section) carries
  `audience="student-only"`. `dita/trainee.ditaval` drives the student
  edition and `dita/instructor.ditaval` the instructor's; each names both
  tokens, so neither publish warns about the other.
- **Self-contained publications.** Each ditamap lives inside its publication
  folder (`dita/<pub>/<pub>.ditamap`) beside its own copy of the common
  static pages, so a folder can be opened and published on its own.

## Folder structure

```text
dita/                  committed DITA: one folder per publication + the two DITAVALs
  main/                  Welcome · Security · Week 1…4 → grams
  progress-test-1…4/     Welcome · Security · Grams
  final-assessment-1/
static/                source of the common pages copied into every publication
theme/                 Oxygen template (pptx-transform/, design notes in its docs/)
  glc-client/            per-PC glc: handler install files (#199)
  sync.py                dev-host design loop (never ships)
demo/oxygen-sample/    nine-page miniature publication + committed Oxygen builds
scripts/publish_html.py  DITA-OT HTML preview (dev/CI only)
pptx-transform.xpr     Oxygen project: the instructor and student scenarios
tests/                 stdlib unittest suite; tests/web/ is the Jest layer
docs/                  how the documentation is kept up to date
.github/               CI, PR previews, gh-pages, release packaging, GramFrame bumps
```

`static/` is the master copy of the Welcome and Security pages: the
generator copied it into each publication. Edit a page there **and** in each
`dita/<pub>/` copy (they are deliberately duplicated, so each publication
publishes on its own).

## Keeping the documentation up to date

Update the documentation in the same pull request as the change it
describes. `docs/updating-docs.md` in the repository lists the documents,
which to check for each kind of change, and when to review them all. (It is
not part of the release zip.) If something in this README is wrong on the
target, send the correction back: the next release overwrites this copy.

## Getting template updates onto the target — GitHub releases

Every merge to `main` that touches `theme/`, `static/` or this README runs
the *Package release* workflow, which publishes a GitHub release carrying
`aaac-pipeline-vX.Y.Z.zip` and a matching `.sha256` file. The zip carries
`theme\`, `static\` and `README.md` — **no Python, and no DITA**: the
target's DITA is its own, and a release never touches it. An update is:

1. On a connected host, download both assets from the latest release.
2. After the removable-media transfer, verify on the target:
   `certutil -hashfile aaac-pipeline-….zip SHA256` and compare against the
   `.sha256` file.
3. Extract over `ROOT\` (e.g. `C:\dev\aaac`), overwriting. The Oxygen
   scenarios already point at `ROOT\theme\pptx-transform\pptx-transform.opt`,
   so the next publish uses the new template.

Releases before 3.0.0 also carried one folder per styling concern beside the
template (`theme\gramframe-oxygen\`, `theme\oxygen-dark-mode\`,
`theme\glc-launch\` and eight more). Every one of those payloads was already
inside `theme\pptx-transform\`, which is what the scenarios publish with, so
nothing read them. Extracting a newer release over `ROOT\` does not remove
them: delete every folder under `ROOT\theme\` except `pptx-transform\` and
`glc-client\`, and the loose `theme\gram-index-grid.css`. The `.glc`
handler's per-PC files moved from `theme\glc-launch\client\` to
`theme\glc-client\`; a PC that already has the handler installed is
unaffected.

Releases up to the generator's retirement also carried the pipeline scripts
and REPL wrappers under `scripts\` and `wrappers\`. They are no longer
updated; delete them from the target at leisure.

#### Release versions

Releases are numbered with semantic versions and tagged
`aaac-pipeline-vX.Y.Z`; the first is **1.0.0**. (The calendar-tagged releases
before it, `v2026.11.27-86` and so on, stay on the releases page as a record.)
The number tells the receiving operator whether to act:

| Digit | How it is chosen | Meaning for the target |
| --- | --- | --- |
| Patch | the default | Cosmetic or internal. The target can stay as it is. |
| Minor | `[minor]` in a commit message or PR title | Worth transferring: new behaviour or changed rendering (a GramFrame upgrade, a template CSS/XSLT change). |
| Major | `[major]` in a commit message or PR title | Must transfer, and the receiving procedure changed (a new Oxygen base, a renamed or removed payload file). |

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
workflow*).


## Running tests

### Python `unittest`

```bash
python -m unittest discover tests/
```

Standard library only, no install step, under a minute. It covers the
release packaging and the template's cross-file wiring
(`test_package_release.py` — the guard between an edit and a manual Oxygen
run), the theme, the GramFrame bump and release-version scripts, and
`publish_html.py`'s DITA-OT contract (mocked at the `subprocess` boundary),
including that every topicref in the committed `dita/` resolves.

### Jest — rendered HTML output

```bash
npm install        # one-off, on a host with internet access
npm test
```

The Jest layer (`tests/web/`) checks the *rendered* `html/` tree, so run it
after `python scripts/publish_html.py`. CI's web job renders `html/` from the
committed `dita/` and runs it on every PR. It asserts:

- **No leakage of "instructor" content into the student edition** —
  recursive case-insensitive grep over every file and every path
  segment under `html/student/`.
- **Gram heading shape** — every student-edition gram page has a
  heading matching `/^Gram \d+$/` (no vessel name, no separator).
- **URL parity** — every path under `html/instructor/` has a
  corresponding sibling under `html/student/` and vice versa.
- **Shared landing page** — `html/index.html` exposes two
  unambiguous links to the two editions.

Output idempotency (byte-identical HTML across publish runs) is verified by
the gh-pages regenerate workflow, which publishes twice and tree-compares.

## Publishing to HTML (optional)

DITA-OT renders the committed DITA tree to HTML5 for development
sanity-checks. **Oxygen XML Author remains the production publishing
path** — the DITA-OT preview is for inspection only.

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

Render the committed tree:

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
welcome-page tile, so listing grams at the root floods the nav. Every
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
rather than every gram landing on one very long page. A new `main` gram
belongs under one of the weeks: add its topicref inside that week's
`<topicref>`, in gram-number order.

The common pages come from `static/` at the repo root: top-level `*.dita`
(Welcome first, Security second, any extras alphabetical) plus their image
subfolders. Each publication folder carries its own copy, referenced by bare
filename beside the in-folder ditamap — no `../`. Edit `static/welcome.dita`
and `static/security.dita` in Oxygen like any topic, then copy the change into
each `dita/<pub>/` — the committed pages are mock development content. See [`static/README.md`](static/README.md).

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
   — the file beside `trainee.ditaval` at the root of the DITA tree. It strips the
   one piece of student-only content (the in-body 7 Questions section,
   `audience="student-only"`) and keeps everything else. Left blank, the
   section still reaches the HTML and is only hidden by
   `resources/student-only.css`; and a filter that has no rule for
   `student-only` makes Oxygen end every publish with *"No rule for
   audience=student-only was found in the DITAVAL file"*. Both
   DITAVALs name both audience tokens, so neither edition logs that.

3. On the **Templates** tab, select `theme\pptx-transform\pptx-transform.opt` —
   the project's own publishing template, which carries every customisation
   already wired in (GramFrame, dark mode, gram nav, protective
   marking, search visibility, corporate logo, `.glc` launcher). Both editions
   publish **dark, with no theme picker**, with **no print button** and **no
   "Generated by Oxygen" footer** (template parameters
   `webhelp.show.print.link` and `webhelp.footer.include`, both `no`; see
   `theme/pptx-transform/docs/oxygen-chrome-trim.md`). With an older template still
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
local edit here. See `theme/pptx-transform/docs/oxygen-protection.md`.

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

   Use the absolute drive-letter path to the `trainee.ditaval` file at the root
   of the DITA tree (one level above the per-publication subfolders).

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
   is no separate student template (see `theme/pptx-transform/docs/oxygen-hide-search.md`).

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
Policy — see `theme/pptx-transform/docs/glc-launch.md` (issue #199).

##### Installing the `glc:` handler by hand (whole PC)

For a PC outside Group Policy, or to check or re-install the handler on one
PC, use the two files in `theme/glc-client/`. The release zip carries
them too, so on the target they are at `ROOT\theme\glc-client\`:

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
`reg add` commands in `theme/glc-client/TRIAL.md` work with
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
publishing again — by hand. The full `dita/` tree is too slow a loop for
that, so `demo/oxygen-sample/dita/` holds a **miniature publication**: nine
gram pages that still exercise the week IA, the flat progress-test nav, the
static common pages, lofar/WAV/analysis/demon blocks, and per-week numbering.
One page (`main/week-1/gram-02`) carries **two demons and five lofargrams**, a
combination built specifically to stretch the template.

Open `demo/oxygen-sample/dita/main/main.ditamap` in Oxygen and publish. It is
plain committed DITA now, like `dita/`: edit it by hand. (It was generated from
a sample CSV; that CSV and its regenerate script are at `generator-final`.)
### The design loop

Design work happens against the **real Oxygen output**, not the DITA-OT dev
preview. Oxygen's WebHelp chrome (`.wh_tools`, `.wh_content_area`, the tiles
welcome page) exists in no other renderer, so a rule tuned anywhere else has to
be re-verified here anyway — and the preview carries no stylesheet of its own.

Two **committed Oxygen builds** sit beside their DITA:
`published/{instructor,student}/<publication>/` for every publication in
`dita/`, and `demo/oxygen-sample/published/…` for the sample. The two
`pptx-transform.xpr` scenarios write to `${cfd}/../../published/<edition>/${cfn}`
— the `published/` folder next to whichever `dita/` tree the ditamap is in,
in a folder named after the ditamap — so a design change lands as a reviewable
HTML diff. `theme/sync.py` drives the loop, and is the one command
to run after anything:

```bash
# edit a stylesheet under theme/pptx-transform/resources/, then
python theme/sync.py
# hard-refresh published/index.html (or the sample's) — no republish
```

It copies the template's files (`theme/pptx-transform/`) into each published
build's
`<edition>/<publication>/oxygen-webhelp/template/`, where Oxygen deploys the
template's own files verbatim — which is what makes the last step a refresh
rather than a rebuild. It finds those builds by looking for an
`oxygen-webhelp/template` at **any** depth under either `published/`, so a change to
the publication folder layout cannot leave it silently matching nothing.
Republish from Oxygen only when the DITA changed or a `.opt` parameter
did, then run it again: it also **normalises** the per-publish stamps a fresh
publish leaves behind (the 14-digit `buildId` cache-buster on every asset href,
the sitemap's `<lastmod>`), so a republish diffs as the design change alone
rather than rewriting every page.

`theme/sync.py` is dev-host tooling and never ships in the release zip.

Each `published/index.html` is hand-written and sits above its builds (six
publications × two audiences at the root; two × two in the sample), because
Oxygen publishes each ditamap independently and generates no entry point over
them. Add a card there when a publication is added; nothing generates that
list. The root `published/` tree is then copied verbatim to **gh-pages under
`/oxygen/`**, and the sample's under `/oxygen/sample/`, by
`regenerate-html.yml` — a copy, not a build, since the WebHelp CLI needs a
licence CI does not have. What a reviewer sees online is therefore exactly the
tree you committed: republish by hand, run `theme/sync.py`, commit, and the
push to `main` syncs it. (The DITA-OT dev preview is published separately, and
stays at `/html/`.)

New styling hooks belong in the **DITA source** — an `outputclass` on the
element — never in a preview-only post-processing step, so both renderers
see them.

## Known limitations

- **The publish cannot be verified locally.** The Oxygen WebHelp CLI needs a
  licence this project does not have, so every template change ends in a
  manual Oxygen run. `tests/test_package_release.py`'s cross-file wiring
  checks are what stand between an edit and that run.
- **The common pages are duplicated per publication.** Oxygen publishes each
  ditamap independently, so each publication folder carries its own copy of
  `static/`. An edit to a common page has to be made in each copy.
