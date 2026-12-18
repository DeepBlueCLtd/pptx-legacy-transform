# `static/` — common pages for every publication

This is the master copy of the shared pages. **Each** publication folder under
`dita/` carries its own copy, and every ditamap references the top-level
`*.dita` files as its **first entries** — before the weeks (`main`) or the
**Grams** navigation folder (the progress tests). The result: every published edition
opens with the same shared pages and a compact top-level nav
(**Welcome · Security · Grams**) instead of one nav entry per gram.

```
static/
├── welcome.dita     ← shown first  (id="welcome")
├── security.dita    ← shown second (id="security")
└── images/          ← assets the pages reference, copied verbatim
    └── welcome-banner.png
```

Conventions:

- **Order** — `welcome.dita` then `security.dita`; any further top-level
  `*.dita` you add follow alphabetically.
- **Self-contained hrefs** — keep image and cross-references *relative*
  (e.g. `images/welcome-banner.png`, `security.dita`). The pages are copied
  beside the ditamap, so relative hrefs resolve as authored; no `../`.
- **Edit in Oxygen** like any DITA topic. The files carry the OASIS DOCTYPE so
  Oxygen recognises them.

**After an edit here, copy the change into every `dita/<pub>/`.** The
retired generator used to do that copy; it is now a manual step. The
duplication is deliberate: Oxygen publishes each ditamap on its own, so each
publication folder must be self-contained.

> The content here is **mock development material** — replace `welcome.dita`
> and `security.dita` with the real pages before delivery.
