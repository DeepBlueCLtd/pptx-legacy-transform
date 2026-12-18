# Publish dark, with no theme picker (issue #173)

The Oxygen WebHelp Responsive template offers the reader a **light / dark
theme menu** (Auto · Light · Dark) and defaults to whatever their browser
prefers. The AAAC publications are read as **dark** — a spectrogram reads
better on a dark page — so the production Oxygen publish should ship dark
and offer no choice.

The `pptx-transform` template does both, with two small files
(`resources/dark-mode.css`, `resources/dark-mode.js`), a head fragment
(`page-templates-fragments/libraries/dark-mode.xml`) and one `.opt`
parameter.

## How it works

Oxygen marks a dark page by setting **`data-wh-theme="dark"` on the `<html>`
element**; the template's own stylesheet swaps its CSS custom properties under
`:root[data-wh-theme="dark"]`. Light is simply the **absence** of that
attribute.

The stock `themes.js` sets the attribute at load time from the reader's stored
choice (localStorage) or their `prefers-color-scheme`. Crucially it only ever
**sets** the attribute — nothing but a click in the theme menu removes it. So:

1. **`resources/dark-mode.js`** pins `data-wh-theme="dark"` on `<html>`. It is
   loaded from a `<head>` fragment **without `defer`**, so it runs before the
   first paint (a deferred version would flash light for a frame). Whatever
   `themes.js` decided, and whatever the reader picked on an earlier visit,
   the page renders dark.
2. **`resources/dark-mode.css`** hides `.wh_theme` — the header wrapper holding
   the `#wh_theme_button` toggle and the Auto/Light/Dark dropdown that
   `topic.js` builds inside it — so the published output carries no control
   that could unpin the theme.

Both editions share this, exactly like the rest of the template: nothing here is
audience-aware, so instructor and student pages are dark alike.

The two files were checked against a real WebHelp Responsive 28.1 page (the
Oxygen user guide's own output) driven headlessly: with these files in the
`<head>`, the page came up dark and the picker hidden for every combination of
browser `prefers-color-scheme` (light/dark) and previously stored choice
(none/light/dark); without it, the same page followed the browser and showed
the picker.

## How it is wired

In `pptx-transform.opt`:

- **Dark mode stays enabled**: `webhelp.enable.dark.mode` = `yes`. The
  template's dark palette is what `dark-mode.js` selects. Setting it to `no`
  removes the theme menu from the generated markup (making the CSS redundant),
  but it also switches off Oxygen's own dark-mode plumbing, and whether the
  template still emits its dark palette in that state is untested. Leave it
  `yes`, the state this was verified against, and let `dark-mode.css` hide the
  menu.
- **`resources/dark-mode.css`** is a `<css>` entry after the stock styles, so it
  wins the cascade.
- **The head fragment** `page-templates-fragments/libraries/dark-mode.xml` is
  bound to **`webhelp.fragment.head`**, which injects into the head of *every*
  page type (welcome, topic, search results, index terms), so the welcome page
  is dark too. It is a different placeholder from GramFrame's
  `webhelp.fragment.head.topic.page`, which matters: Oxygen binds **one**
  fragment per placeholder. Moving the `<script>` into a topic-page-only
  fragment would leave the welcome and search pages light.

**To check a publish** of both editions: every page (welcome, a gram topic, the
search-results page) renders dark on first load with no light flash; there is
no theme button in the header; and a browser set to *prefer light* still gets
the dark output. If you had previously chosen "Light" in the menu, clear the
site's local storage once to prove it: the page must come back dark
regardless.

## Keeping the rest of the template in step

`gram-nav-bar.md` is already dark-styled — its link chips use literal dark
palette colours rather than the template's custom properties — so it needs
nothing. `gram-fill-width.md` sets no colours at all — it only sizes the gram
— so it is theme-agnostic and needs nothing either. Oxygen's own "On this page"
mini-TOC used to need a dark repaint; the template now publishes with
`webhelp.show.topic.toc=no` and never emits it (issue #179), so that concern
is gone.

## Sources

- Dark mode and the `webhelp.enable.dark.mode` parameter (and the
  `:root[data-wh-theme="dark"]` contract):
  <https://www.oxygenxml.com/doc/versions/28.0/ug-webhelp-responsive/topics/webhelp-create-dark-mode-ready-publishing-template.html>
- `webhelp.fragment.head` — "display a given XHTML fragment in the header
  section in **all** types of pages":
  <https://www.oxygenxml.com/doc/ug-webhelp-responsive/topics/webhelp-responsive-plugin-additional-parameters.html>
- Adding custom CSS via a Publishing Template `.opt` `<css>` resource:
  <https://www.oxygenxml.com/doc/versions/26.1/ug-webhelp-responsive/topics/webhelp-customizing-with-css.html>
