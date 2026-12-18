# GramFrame in the Oxygen publish

The part of the `pptx-transform` template that makes the **production Oxygen publish** render
interactive grams, exactly as `publish_html.py` already does for the dev/CI
HTML preview: the pinned bundle `resources/gramframe.bundle.js` (release
named in `resources/VERSION`) and the head fragment
`page-templates-fragments/libraries/gramframe.xml` that loads it.

## What it does

Every spectrogram in the DITA is a `<table outputclass="gram-config">`
carrying the four parameter rows GramFrame expects. Oxygen passes `outputclass`
through to the HTML `@class`, so the published page has `<table class="gram-config">`.
Loading **`gramframe.bundle.js`** on that page upgrades each gram into an
interactive viewer; it no-ops on pages with no `gram-config` table.

## How it is wired

- **The bundle** sits at `resources/gramframe.bundle.js`. Oxygen's
  `resources/**/*` fileset copies it to the output at
  `oxygen-webhelp/template/resources/gramframe.bundle.js`.
- **The head fragment** `page-templates-fragments/libraries/gramframe.xml` is
  bound in `pptx-transform.opt` to `webhelp.fragment.head.topic.page`, inside
  `<html-fragments>`. That wrapper element is `html-fragments`, **not**
  `fragments`: Oxygen's schema rejects a bare `<fragments>` (or a `<fragment>`
  placed directly under `<webhelp>`), failing the publish with `Build failed
  with an exception: null`. Oxygen binds one fragment per placeholder, so this
  one cannot be shared (dark mode takes the all-pages `webhelp.fragment.head`).
- `tests/test_package_release.py` guards the binding and holds the bundle
  byte-identical to `scripts/vendor/gramframe/`, so the Oxygen output and the
  `publish_html.py` preview render grams the same way.

**To check a publish**, open a topic with at least one spectrogram gram in a
browser and confirm the static gram image upgrades to the interactive viewer,
and that a page with no gram table is unaffected.

## Bumping GramFrame

One command writes every vendored copy and its `VERSION` file from the newest formal
release at <https://github.com/DeepBlueCLtd/GramFrame/releases>:

```bash
python .github/scripts/update_gramframe.py    # fetch + write every vendored copy
python theme/sync.py                          # -> committed Oxygen builds
python -m unittest discover tests/            # z-index + drift guards
```

Then commit, and re-check a gram page in a browser (see *To check a publish* above) — the bundle
is the renderer, so a version bump is a visual change, not just a file swap.

The bundle stays **committed and pinned**; the release zip is never built from
a live download. Two reasons, both in the script's header: the deliverable has
to be byte-identical when rebuilt (`tests/test_package_release.py` checks), and
the bundle that reaches an air-gapped box should be one the suite here has
actually run against. `--check` is the standing guard — it reports a stale pin
without changing anything, and the *Package release* workflow runs it so a
release cannot quietly ship a GramFrame two versions behind (issue #181).

You rarely need to run the three commands by hand: the **Bump GramFrame**
workflow (`.github/workflows/bump-gramframe.yml`) runs the same `--check`
weekly (and on *Run workflow*), and when the pin is stale performs exactly
that sequence on a runner and opens a pull request on the `bump/gramframe`
branch — the suite's outcome is in the PR body. Review it as you would a manual
bump (still open a gram page), and merge; the merge
touches `theme/**`, so it cuts a pipeline release carrying the new bundle.
A PR opened with the workflow's own token does not trigger the PR-preview
build; add a `GRAMFRAME_BUMP_TOKEN` repository secret (see the workflow
header) if you want that too.
