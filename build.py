#!/usr/bin/env python3
"""Build index.html from data/publications.json and overrides.json.
Python 3 standard library only, no network access.

Run: python build.py   (after python fetch.py to refresh the data)
"""
import html
import json
import os
import re
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
WP = "https://wp.lancs.ac.uk/mortlab/"
FAVICON = "https://wp.lancs.ac.uk/mortlab/files/2019/11/cropped-logo-2-270x270.png"
SCHOLAR = "https://scholar.google.com/citations?user=69PJxiQAAAAJ&hl=en"
LAB_START = 2016  # first year listed under "The Mort Lab, Lancaster University"

MENU = [
    ("Home", "http://wp.lancs.ac.uk/mortlab"),
    ("Projects", WP + "members/"),
    ("Gallery", "https://richiemort79.github.io/mortlab-gallery/"),
    ("Publications", None),  # this page
    ("Resources", WP + "resources/"),
    ("Code", WP + "mort-lab-code/"),
    ("Fucci", WP + "r26fucci2a-applications/"),
    ("Contact", WP + "contact/"),
    ("Profiles", WP + "profiles/"),
    ("Outreach", WP + "outreach/"),
]


def esc(s):
    return html.escape(s or "", quote=True)


def safe_title(t):
    """Escape a title but keep <i>, <sub> and <sup>."""
    t = esc(t)
    return re.sub(r"&lt;(/?(?:i|sub|sup))&gt;", r"<\1>", t)


def norm(t):
    return re.sub(r"[^a-z0-9]+", " ", re.sub(r"<[^>]+>", "", t or "").lower()).strip()


def load():
    with open(os.path.join(HERE, "data", "publications.json"), encoding="utf-8") as f:
        pubs = json.load(f)["publications"]
    ov = {}
    path = os.path.join(HERE, "overrides.json")
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            ov = json.load(f)
    hide = ov.get("hide", [])
    hide_doi = {h.lower() for h in hide if not h.startswith("title:")}
    hide_title = [norm(h[6:]) for h in hide if h.startswith("title:")]
    edits = {k.lower(): v for k, v in ov.get("edit", {}).items()}

    out = []
    show = {d.lower() for d in ov.get("show", [])}
    for p in pubs:
        if p.get("hidden") and (p.get("doi") or "").lower() not in show:
            continue
        if (p.get("doi") or "").lower() in hide_doi or any(norm(p.get("title")).startswith(t) for t in hide_title):
            continue
        p = dict(p)
        p["year"] = (p.get("date") or [0])[0]
        p.update(edits.get((p.get("doi") or "").lower(), {}))
        out.append(p)
    for a in ov.get("add", []):
        a = dict(a)
        a.setdefault("date", [int(a.get("year", 0)), 12, 31])
        a.setdefault("year", a["date"][0])
        out.append(a)
    out.sort(key=lambda p: (int(p["year"]), p.get("date") or [0, 0, 0]), reverse=True)
    return out


def cite(p):
    title = safe_title(p.get("title"))
    end = "" if re.search(r"[?!.]$", p.get("title") or "") else "."
    doi = p.get("doi")
    url = p.get("url") or (f"https://doi.org/{doi}" if doi else
                           f"https://pubmed.ncbi.nlm.nih.gov/{p['pmid']}/" if p.get("pmid") else None)
    head = f'<a href="{esc(url)}">{title}{end}</a>' if url else f"{title}{end}"
    parts = [head]
    if p.get("authors"):
        parts.append(esc(p["authors"].rstrip(".")) + ".")
    if p.get("journal"):
        parts.append(f"<em>{esc(p['journal'])}.</em>")
    ref = str(p["year"])
    if p.get("volume"):
        ref += f";{esc(p['volume'])}"
        if p.get("issue"):
            ref += f"({esc(p['issue'])})"
        if p.get("pages"):
            ref += f":{esc(p['pages'])}"
    elif p.get("pages"):
        ref += f":{esc(p['pages'])}"
    parts.append(ref + ".")
    if doi:
        parts.append(f'doi:<a href="https://doi.org/{esc(doi)}">{esc(doi)}</a>.')
    elif p.get("pmid"):
        parts.append(f'PMID:<a href="https://pubmed.ncbi.nlm.nih.gov/{esc(p["pmid"])}/">{esc(p["pmid"])}</a>.')
    return "<p>" + " ".join(parts) + "</p>"


def build():
    pubs = load()
    lab = [p for p in pubs if int(p["year"]) >= LAB_START]
    before = [p for p in pubs if int(p["year"]) < LAB_START]
    body = []

    def section(heading, items):
        body.append(f"<h2>{heading}</h2>")
        year = None
        for p in items:
            if p["year"] != year:
                year = p["year"]
                body.append(f"<h3>{year}</h3>")
            body.append(cite(p))

    if lab:
        section(f"The Mort Lab, Lancaster University ({LAB_START}–present)", lab)
    if before:
        first = min(int(p["year"]) for p in before)
        section(f"Before the Mort Lab ({first}–{LAB_START - 1})", before)

    menu = []
    for label, href in MENU:
        if href is None:
            menu.append(f'<li><a href="./" class="active" aria-current="page">{label}</a></li>')
        else:
            menu.append(f'<li><a href="{esc(href)}">{label}</a></li>')

    page = TEMPLATE.format(
        favicon=esc(FAVICON), wp=esc(WP), scholar=esc(SCHOLAR),
        orcid="https://orcid.org/0000-0002-3566-8217",
        menu="\n          ".join(menu),
        body="\n    ".join(body),
        count=len(pubs),
        updated=date.today().strftime("%-d %B %Y"),
        year=date.today().year,
    )
    with open(os.path.join(HERE, "index.html"), "w", encoding="utf-8", newline="\n") as f:
        f.write(page)
    print(f"Wrote index.html with {len(pubs)} publications.")


# Header mirrors the Astra theme on wp.lancs.ac.uk/mortlab (same as the gallery
# page); content area mirrors the light WordPress Publications page.
TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Publications – The Mort Lab</title>
<meta name="description" content="Publications from the Mort Lab, Lancaster University.">
<link rel="icon" href="{favicon}">
<style>
  *, *::before, *::after {{ box-sizing: border-box; }}
  html {{ font-size: 100%; }}
  html, body {{ margin: 0; padding: 0; }}
  body {{
    background: #fafafa; color: #2b2b2b;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Oxygen-Sans, Ubuntu, Cantarell, "Helvetica Neue", sans-serif;
    font-size: 1rem; line-height: 1.65;
    min-height: 100vh; display: flex; flex-direction: column;
  }}
  a {{ color: #046bd2; text-decoration: none; }}
  a:hover {{ color: #045cb4; }}
  :focus-visible {{ outline: 2px solid #046bd2; outline-offset: 2px; }}
  .wrap {{ max-width: 1240px; margin: 0 auto; padding: 0 20px; width: 100%; }}

  /* Header */
  .site-header {{ background: #0d0d0d; border-bottom: 1px solid #d1d5db; position: relative; }}
  .site-header .wrap {{ display: flex; align-items: center; justify-content: space-between; min-height: 80px; }}
  .site-title {{ font-size: 1.625rem; font-weight: 600; line-height: 1.23; padding: 1em 0; margin: 0; }}
  .site-title a, .site-title a:hover {{ color: #f0f0f0; }}
  .main-nav ul {{ list-style: none; margin: 0; padding: 0; display: flex; }}
  .main-nav a {{ display: block; padding: 0 1em; line-height: 80px; color: #f0f0f0; transition: color .2s linear; }}
  .main-nav a:hover {{ color: #045cb4; }}
  .main-nav a.active {{ color: #f0f0f0; }}
  .main-nav a.active:hover {{ color: #045cb4; }}
  .menu-toggle {{ display: none; background: none; border: 0; padding: 8px; margin-right: -8px; color: #f0f0f0; cursor: pointer; }}
  .menu-toggle svg {{ width: 20px; height: 20px; fill: currentColor; display: block; }}
  .menu-toggle .icon-close {{ display: none; }}
  .menu-toggle[aria-expanded="true"] .icon-open {{ display: none; }}
  .menu-toggle[aria-expanded="true"] .icon-close {{ display: block; }}
  @media (max-width: 921.98px) {{
    html {{ font-size: 91.2%; }}
    .menu-toggle {{ display: block; }}
    .main-nav {{ display: none; position: absolute; top: 100%; left: 0; right: 0; z-index: 50; background: #ffffff; }}
    .main-nav.open {{ display: block; }}
    .main-nav ul {{ flex-direction: column; padding: 0; }}
    .main-nav a, .main-nav a.active {{ line-height: 3; padding: 0 20px; color: #045cb4; }}
    .main-nav a:hover, .main-nav a.active {{ background: #f0f5fa; color: #045cb4; }}
  }}

  /* Content */
  main {{ flex: 1 0 auto; }}
  main .wrap {{ padding-top: 3em; padding-bottom: 3em; }}
  @media (max-width: 921.98px) {{ main .wrap {{ padding-top: 2em; }} }}
  h1 {{ font-size: 2rem; font-weight: 600; line-height: 1.4; margin: 0 0 0.6em; }}
  h2 {{ font-size: 1.875rem; font-weight: 600; line-height: 1.3; margin: 1.2em 0 0.5em; }}
  h3 {{ font-size: 1.5rem; font-weight: 600; line-height: 1.3; margin: 1.2em 0 0.5em; }}
  @media (max-width: 921.98px) {{ h1 {{ font-size: 1.875rem; }} h2 {{ font-size: 1.5625rem; }} h3 {{ font-size: 1.25rem; }} }}
  .content {{ max-width: 1200px; }}
  .content p {{ margin: 0 0 1em; overflow-wrap: anywhere; }}
  hr {{ border: 0; border-top: 1px solid #d1d5db; margin: 1.5em 0; }}
  .note {{ font-size: 0.875rem; color: #555; }}

  /* Footer */
  footer {{ text-align: center; font-size: 1rem; }}
  footer .wrap {{ min-height: 60px; display: flex; align-items: center; justify-content: center; padding-top: 1em; padding-bottom: 1em; }}
  footer p {{ margin: 0; }}
</style>
</head>
<body>
<header class="site-header">
  <div class="wrap">
    <p class="site-title"><a href="{wp}" rel="home">The Mort Lab</a></p>
    <button type="button" class="menu-toggle" id="menu-toggle" aria-expanded="false" aria-controls="main-nav" aria-label="Main menu toggle">
      <svg class="icon-open" viewBox="0 0 20 20" aria-hidden="true"><rect y="3" width="20" height="2"/><rect y="9" width="20" height="2"/><rect y="15" width="20" height="2"/></svg>
      <svg class="icon-close" viewBox="0 0 20 20" aria-hidden="true"><path d="M3.5 2.1 10 8.6l6.5-6.5 1.4 1.4L11.4 10l6.5 6.5-1.4 1.4L10 11.4l-6.5 6.5-1.4-1.4L8.6 10 2.1 3.5z"/></svg>
    </button>
    <nav class="main-nav" id="main-nav" aria-label="Primary Site Navigation">
      <ul>
          {menu}
      </ul>
    </nav>
  </div>
</header>
<main>
  <div class="wrap content">
    <h1>Publications</h1>
    <p>Publications in reverse chronological order. For a complete list see <a href="{scholar}">Google Scholar</a> or <a href="{orcid}">ORCID</a>.</p>
    <p class="note">{count} publications. Updated automatically from ORCID; last updated {updated}.</p>
    <hr>
    {body}
  </div>
</main>
<footer>
  <div class="wrap"><p>Copyright © {year} <a href="{wp}">The Mort Lab</a></p></div>
</footer>
<script>
(function () {{
  var toggle = document.getElementById("menu-toggle"), nav = document.getElementById("main-nav");
  toggle.addEventListener("click", function () {{
    var open = toggle.getAttribute("aria-expanded") !== "true";
    toggle.setAttribute("aria-expanded", open ? "true" : "false");
    nav.classList.toggle("open", open);
  }});
  document.addEventListener("keydown", function (e) {{
    if (e.key === "Escape" && nav.classList.contains("open")) {{ toggle.click(); toggle.focus(); }}
  }});
}})();
</script>
</body>
</html>
"""

if __name__ == "__main__":
    build()
