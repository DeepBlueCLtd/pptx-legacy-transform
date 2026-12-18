# `oxygen-sample/` — a miniature publication for Oxygen template work

A **small, committed DITA publication** for iterating on the OxygenXML
Responsive WebHelp template and the `theme/` overlays without republishing the
whole of `dita/`.

Publishing is a manual step on a technical author's machine, so the iteration
loop is gated by how long Oxygen takes to render. The full `dita/` tree is far
too slow to tune a stylesheet against. This sample is nine
gram pages that still exercise **everything** the real publications do:

- the `main` week IA — two week chapter sub-documents, each a top-level ditamap
  entry with its own gram index;
- the flat `progress-test-1` shape — grams demoted under a single `Grams`
  landing page;
- the common static pages (`Welcome`, `Security`, `7 Questions`);
- inline GramFrame **lofar** stages, `.wav`-backed **WAV** viewer links, and
  instructor-only **analysis sheets** (one with its unreferenced Word original);
- **demon** images leading a gram page at the fixed 0 – 40 Hz band;
- per-week gram renumbering (`target_gram_id`).

## What's here

| Path | Role |
|---|---|
| `dita/` | **Committed DITA.** The tree you open in Oxygen; edit it by hand like `dita/` at the repo root. |
| `published/` | **The committed Oxygen build** — both editions, written straight here by the `.xpr` scenarios. The design loop edits against this tree. |

`dita/` was produced by the now-retired generator from a trimmed sample CSV
(`sample.csv`, with its `regenerate.py`), both preserved at the `generator-final`
tag. Nothing regenerates it any more: it is maintained like any other DITA.

## The roster

Every gram carries an analysis sheet. `main` grams are renumbered contiguously
per week, so the source gram number and the published one differ.

| Publication | Source gram | Published as | What it covers |
|---|---|---|---|
| `main` / Week 1 | Week 1 Gram 1 | `week-1/gram-01` | minimal page; `analysis.docx` copied beside the topic, unreferenced (feature 013) |
| `main` / Week 1 | Week 1 Gram 2 | `week-1/gram-02` | **the stretch page — 2 demons + 5 lofargrams** |
| `main` / Week 1 | Week 1 Gram 13 | `week-1/gram-03` | interleaved media → `Lofar 1`, `WAV 1`, `Lofar 2`, `Lofar 3` (independent counters) |
| `main` / Week 2 | Week 2 Gram 2 | `week-2/gram-01` | four lofars + a Word original |
| `main` / Week 2 | Week 2 Gram 12 | `week-2/gram-02` | a second `.wav` case, in a different week |
| `main` / Week 2 | Week 2 Gram 14 | `week-2/gram-03` | shortest page |
| `progress-test-1` | Grams 1, 10, 11 | `gram-01`, `gram-10`, `gram-11` | the flat nav shape; native numbering (only `main` is renumbered) |

**The stretch page is partly synthetic.** No gram in the corpus has five
lofars, so its fifth lofar borrows Week 1 Gram 13's `Lofar 3` image (as
`lofar-3-abc.png`), and its two demons were hand-written rows at the fixed
0 – 40 Hz band. The five lofars deliberately carry different
`bandwidth`/`bandcentre` values, so the GramFrame axis rendering varies down
the page.

## Publishing in Oxygen

The two `webhelp-responsive` scenarios in `pptx-transform.xpr` are already
associated with this tree's ditamaps:

| Setting | Instructor edition | Student edition |
|---|---|---|
| Input | `demo/oxygen-sample/dita/main/main.ditamap` | same |
| DITAVAL | `${cfd}/../instructor.ditaval` | `${cfd}/../trainee.ditaval` |
| Output | `${pd}/demo/oxygen-sample/published/instructor/${cfn}` | `${pd}/demo/oxygen-sample/published/student/${cfn}` |
| Temp | under `temp/` (already git-ignored) | under `temp/` |

The DITAVAL path is relative to the ditamap's folder (`${cfd}`), so the same
scenario finds the right profile for this tree and for `dita/`.

The scenarios publish **straight into the committed tree**. Afterwards run:

```bash
python theme/sync.py          # normalises the fresh publish's stamps
```

Those same two scenarios are also associated with the full maps under `dita/`.
If you publish one of those here to look at something, it lands in `published/`
too. Discard it (`git checkout` / `git clean`) before committing.

For a CSS or JS change there is no republish at all — `python theme/sync.py`
pushes the overlay into `published/*/oxygen-webhelp/template/` and a hard
refresh shows it. See README.md, "The design loop".

`demo/oxygen-sample/dita/progress-test-1/progress-test-1.ditamap` is the second
publication; publish it the same way when the flat nav shape needs work.

Both scenarios point `templateRoot` at `${pd}/theme/pptx-transform/` — `${pd}`
is the folder holding `pptx-transform.xpr`, i.e. the repo root — so they work
on any clone, on either OS. It used to be an absolute Windows path, which tied
them to one machine. Oxygen rewrites the `.xpr` when you edit a scenario through
its UI, so check the field survived as a variable before committing.

`published/` is **never** verified in CI — Oxygen webhelp output carries a
generated search index and is not byte-reproducible, and Oxygen is not available
on the runners. `theme/sync.py` normalises the two stamps that *would* churn
every page on every republish (the 14-digit `buildId` cache-buster and the
sitemap's `<lastmod>`), so the committed diff reads as the design change alone.
