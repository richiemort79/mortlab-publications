# Mort Lab publications

Publication list for [The Mort Lab](https://wp.lancs.ac.uk/mortlab/), generated from
[ORCID 0000-0002-3566-8217](https://orcid.org/0000-0002-3566-8217) and served by GitHub Pages at
https://richiemort79.github.io/mortlab-publications/

## How it updates

A GitHub Actions workflow (`.github/workflows/update.yml`) runs every Monday, on every push to
`main`, and on demand (Actions tab → *Update publications* → *Run workflow*). It:

1. `fetch.py` — reads your works from ORCID, fills in authors, journal, volume, issue and pages
   from Europe PMC, Crossref and DataCite, and drops conference posters, corrections, duplicates
   and preprints that have since been published. Result: `data/publications.json`.
2. `build.py` — turns that into `index.html` (no network access needed).
3. Commits the data if it changed and deploys the page.

Both scripts are Python 3 standard library only. To preview locally:
`python fetch.py && python build.py`, then open `index.html`.

**Keep ORCID up to date** (turn on Crossref/Europe PMC auto-update in ORCID) and the page follows.

## Fixing entries

Edit `overrides.json` and push; the workflow rebuilds the page.

- `hide` — DOIs (or `"title:Start of title"`) to leave out.
- `show` — DOIs that were hidden automatically but should be listed (each record in
  `data/publications.json` has a `hidden` field saying why).
- `replace_doi` — a wrong DOI on ORCID → the correct one.
- `edit` — DOI → fields to overwrite, e.g.
  `"10.1371/journal.pbio.3004036": {"authors": "Sudderick ZR, Briggs T, ..."}`.
- `add` — entries that are not on ORCID.
