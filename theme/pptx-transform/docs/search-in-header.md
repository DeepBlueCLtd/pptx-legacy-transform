# In-header search box

Part of the `pptx-transform` template: moves the WebHelp **search box into the header bar** and
sizes it as an ordinary header control, instead of leaving it as a full-width
band below the header. It is one stylesheet
(`resources/search-in-header.css`), one small script
(`resources/search-in-header.js`) and a `<body>` fragment
(`page-templates-fragments/libraries/search-in-header.xml`).

## The problem it fixes

Oxygen renders the search box as a **sibling of `<header>`**, not a child of it:

```html
<header class="navbar wh_header"> … title … top menu … </header>
<div class="wh_search_input navbar-form … search">
  <form id="searchForm"> … </form>
</div>
```

and the stock stylesheet gives that band `padding: 40px 0` plus a background
image — `115px 0` on the tiles landing page. So a control one input tall costs
roughly **120px of vertical space on every page**. On a gram page that is space
taken straight off the top of the spectrogram, which is the whole point of the
page (see `gram-nav-bar.md` and `gram-fill-width.md` for the same argument
applied to the right-hand column and the gram's own width).

The header, meanwhile, has room going spare: the publication title sits left,
the top menu right, and the theme picker that used to follow it is hidden by
`oxygen-dark-mode.md`.

## What it does

- `resources/search-in-header.js` moves `.wh_search_input` into the header's
  `.wh_top_menu_and_indexterms_link` — the collapsible group already holding
  the top menu — and stamps `wh_header_search` on `<header>`.
- `resources/search-in-header.css` strips the band's padding and background
  image and sizes the field as a header control (15em, 2.2em tall, full width
  on a narrow screen where the header stacks).

It applies to **every page type that has a search box**: the topic page, the
tiles landing page and the search-results page. The index-terms page has none,
and the script no-ops there.

## Why a script rather than CSS

The band is a **sibling** of `<header>`, and CSS cannot reparent an element.
Absolutely positioning it over the header instead would resolve against
`<body>` — the header is not the nearest positioned ancestor — and the
protective marking bar above it (`oxygen-protection.md`) makes the header's
offset a moving target. Reparenting is the honest version, and it gives the
stylesheet a marker class so nothing is half-restyled when JavaScript is off.

## The two editions

Nothing here is audience-aware. `oxygen-hide-search.md` decides whether the
box exists at all — hidden in the student edition, shown in the instructor's —
and it hides the **whole band**, so the student header carries no empty control
where this script would otherwise have put one.

## How it is wired

In `pptx-transform.opt`:

- **`resources/search-in-header.css`** is a `<css>` entry after the stock
  styles, so it wins the cascade.
- **The fragment** `page-templates-fragments/libraries/search-in-header.xml`
  (which loads `search-in-header.js`) is bound to
  `webhelp.fragment.after.search.input`. Oxygen binds **one fragment per
  placeholder**. This one is deliberate: it is inside the band, after the
  header, on all three page types that have a search box. See the fragment's
  own comment for which placeholders the template has already spent, and the
  trap that `webhelp.fragment.header` / `.footer` are not free (they are how
  Oxygen pulls in `header.xml` and `footer.xml`).

**To check a publish:** the tall search band is gone from the top of every
page; the search field sits in the header beside the top menu; typing a query
and submitting still reaches the search-results page; the search-results page's
own header search behaves the same; and at a narrow width the field goes
full-width with the collapsed menu.

## Oxygen-only, like everything in this template

`.wh_search_input` and `.wh_header` are WebHelp Responsive chrome that exists
in no other renderer — `publish_html.py`'s DITA-OT preview emits neither, and
carries no stylesheet at all. Tune it against the committed Oxygen build;
`theme/sync.py` copies a CSS or JS edit straight into
`demo/oxygen-sample/published/` for a hard refresh, no republish. The fragment
binding, being a `.opt` change, does need one.

## Sources

- HTML fragment placeholders in the WebHelp Responsive page templates:
  <https://www.oxygenxml.com/doc/versions/26.1/ug-webhelp-responsive/topics/whr-html-fragments.html>
