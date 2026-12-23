# Keeping the documentation up to date

Which documents this repository has, when to update them, and what helps you remember.

## The rule

**Whoever makes a change updates the documentation in the same pull request.** The reviewer checks that it was done. This applies equally to people and AI assistants. If nothing needs changing, say so in the pull request.

Nothing updates automatically, and no check can tell whether what a page says is still true.

## The documents

### Kept up to date

| Document | For | Reaches the air-gapped target |
| --- | --- | --- |
| [`README.md`](../README.md) | Anyone. Publishing, scenarios, releases, installing the `glc:` handler, tests | Yes, in the release zip |
| [`theme/pptx-transform/docs/`](../theme/pptx-transform/docs) | Anyone changing the template. One file for each concern, with the reasons and the Oxygen lessons | Yes, in the release zip |
| [`static/README.md`](../static/README.md) | Anyone editing the common pages | Yes, in the release zip |
| [`demo/oxygen-sample/README.md`](../demo/oxygen-sample/README.md) | Anyone testing the template on the sample | No |
| [`CLAUDE.md`](../CLAUDE.md) | AI assistants. Rules and invariants, which people will find useful too | No |

The target has no internet and no one to ask, so the first three must make sense on their own there.

### Kept as a record

These describe the project as it was. **Don't update them**, and don't rely on them for how things work now.

| Document | Describes |
| --- | --- |
| [`specs/`](../specs), numbers 001 to 013, and [`high-level-spec.md`](../high-level-spec.md) | The design of the retired generator. Still the reference for why the DITA is shaped as it is |
| [`backlog.md`](../backlog.md) | The generator's backlog. Current work is in [GitHub issues](https://github.com/DeepBlueCLtd/pptx-legacy-transform/issues) |
| [`presentation/`](../presentation) | Slide walkthroughs from July 2026, shown on the project website |
| [`theme/glc-client/TRIAL.md`](../theme/glc-client/TRIAL.md) | The trial of the `glc:` handler, with its results |

## When to update

| When this changes | Check |
| --- | --- |
| Template styles, scripts, XSLT or page fragments | The file for that concern in `theme/pptx-transform/docs/` |
| A template parameter in the `.opt` file | README, "Configuring Oxygen transformation scenarios", and the concern's file |
| A scenario in `pptx-transform.xpr` | README, "Configuring Oxygen transformation scenarios" and "The design loop" |
| The Oxygen version | README, and **every** file in `theme/pptx-transform/docs/`, because the template relies on details of Oxygen's own pages |
| GramFrame | [`gramframe-oxygen.md`](../theme/pptx-transform/docs/gramframe-oxygen.md), if the upgrade steps or behaviour changed. The version is in the `VERSION` files, so there is nothing to edit for that |
| What the release zip holds, or how it is received | README, "Getting template updates onto the target" |
| The `glc:` handler | README, "Installing the `glc:` handler by hand", and [`glc-launch.md`](../theme/pptx-transform/docs/glc-launch.md) |
| Folders, or the structure of the DITA | README, "Folder structure" and "Project context", and `CLAUDE.md`, "The DITA" |
| Scripts, tests or workflows | README, "Running tests" and "Publishing to HTML", and `CLAUDE.md`, "Commands" |
| A rule or a lesson learned the hard way | `CLAUDE.md`, or the concern's file. Record the reason, not only the rule |

Ordinary edits to gram content don't need a documentation change.

## When to review

- **At each Oxygen upgrade.** Follow the README's scenario steps in the new version, and correct whatever no longer matches.
- **At each minor or major release.** Check the table above against what changed since the last one. The target keeps this copy until the next transfer.
- **When someone on the target reports a problem with the instructions.** They can't fix the copy here, so bring the correction back.

## How changes reach readers

| Reader | Gets the change |
| --- | --- |
| On GitHub | As soon as the pull request is merged |
| On the target | With the next release transferred. Merging a change to the README, `static/` or `theme/` makes a new patch release, even if only the documentation changed |

A documentation change alone is rarely worth a transfer. If the old instructions would cause a mistake, put `[minor]` in the pull request title, so that the target knows to take it.

## Pull requests: show the change

A new pull request starts from a [template](../.github/pull_request_template.md). It asks for **images that let the reviewer check the change without running it**:

- **A visible change:** before and after, taken at the same size. Say what to look at.
- **A new feature:** each main state, and a phone-sized view if the layout changes.
- **Nothing to see:** test output, a diagram or a sample of the result.

Take the images from the real output. If it hasn't been republished from Oxygen yet, say so, and don't present a mock-up as the result. Check every image for names, file paths and real content, because the repository is public.

**Adding an image.** On GitHub, drag it into the description. An AI assistant can't do that, so it commits the image to the pull request's branch, deletes it in the next commit, and links to the first commit: `https://raw.githubusercontent.com/DeepBlueCLtd/pptx-legacy-transform/<commit>/<path>`. The link keeps working and the image doesn't stay in the project.

## The reminder

The preview comment on a pull request asks about the documentation when the template, the Oxygen project, a script, a test or a workflow changed and no document did. It doesn't block a merge, because some changes need no documentation.
