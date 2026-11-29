#!/usr/bin/env python3
"""Fetch the publication list from ORCID and enrich it with Crossref,
Europe PMC and DataCite. Python 3 standard library only.

Writes data/publications.json (one record per work, including ones that are
automatically hidden, with the reason). build.py turns that into index.html.

Run: python fetch.py
"""
import difflib
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
ORCID = "0000-0002-3566-8217"
OWNER = "Mort RL"  # used as author for theses, which ORCID lists without authors
OUT = os.path.join(HERE, "data", "publications.json")
OVERRIDES = os.path.join(HERE, "overrides.json")
UA = "publications-page-builder/1.0 (python-urllib)"

# Work types that are never listed (ORCID type names)
SKIP_TYPES = {"conference-poster", "conference-abstract", "lecture-speech", "data-set",
              "supervised-student-publication", "website", "other-output"}
# DOI prefixes / venue names that mean "preprint"
PREPRINT_PREFIXES = {
    "10.1101/": "bioRxiv",
    "10.64898/": "bioRxiv",
    "10.48550/": "arXiv",
    "10.2139/ssrn": "SSRN",
    "10.21203/": "Research Square",
    "10.20944/": "Preprints",
}
PREPRINT_VENUES = {"biorxiv", "medrxiv", "arxiv", "ssrn", "research square", "preprints"}
CORRECTION_RE = re.compile(r"^\s*(erratum|correction|corrigendum)\b", re.I)


# ---------------------------------------------------------------- helpers

def get_json(url, accept="application/json", tries=3):
    req = urllib.request.Request(url, headers={"Accept": accept, "User-Agent": UA})
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if attempt == tries - 1:
                raise
        except (urllib.error.URLError, TimeoutError):
            if attempt == tries - 1:
                raise
        time.sleep(2 * (attempt + 1))
    return None


def clean_title(t):
    """Strip markup except <i>, <sub>, <sup>; tidy whitespace and trailing dot."""
    if not t:
        return t
    t = re.sub(r"<(/?)(?:em)>", r"<\1i>", t)
    t = re.sub(r"<(?!/?(?:i|sub|sup)>)[^>]+>", "", t)
    t = html.unescape(t)
    t = re.sub(r"\s+", " ", t).strip()
    return t.rstrip(".").strip()


def norm_title(t):
    t = re.sub(r"<[^>]+>", "", t or "").lower()
    t = t.replace("modelling", "modeling")
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def initials(given):
    parts = re.split(r"[\s.]+", given.strip())
    out = ""
    for p in parts:
        if not p:
            continue
        out += "".join(s[0].upper() for s in p.split("-") if s)
    return out


def crossref_authors(c):
    names = []
    for a in c.get("author", []):
        if "family" in a:
            names.append(f"{a['family']} {initials(a.get('given', ''))}".strip())
        elif "name" in a:
            names.append(a["name"])
    return ", ".join(names)


def date_parts(obj):
    try:
        p = obj["date-parts"][0]
        return [int(x) for x in p] + [1] * (3 - len(p))
    except (KeyError, IndexError, TypeError, ValueError):
        return None


def preprint_server(doi, venue):
    d = (doi or "").lower()
    for pre, name in PREPRINT_PREFIXES.items():
        if d.startswith(pre):
            return name
    if venue and venue.strip().lower() in PREPRINT_VENUES:
        return {"biorxiv": "bioRxiv", "arxiv": "arXiv", "medrxiv": "medRxiv"}.get(
            venue.strip().lower(), venue.strip())
    return None


# ---------------------------------------------------------------- sources

def orcid_works():
    d = get_json(f"https://pub.orcid.org/v3.0/{ORCID}/works")
    works = []
    for g in d.get("group", []):
        ids = {}
        for e in (g.get("external-ids") or {}).get("external-id") or []:
            if e.get("external-id-relationship") == "self":
                ids.setdefault(e["external-id-type"], e["external-id-value"])
        # pick the summary with the most information
        best = max(g["work-summary"], key=lambda w: (bool(w.get("journal-title")),
                                                       bool(w.get("publication-date"))))
        pd = best.get("publication-date") or {}
        ymd = [int((pd.get(k) or {}).get("value") or 1) for k in ("year", "month", "day")]
        if not (pd.get("year") or {}).get("value"):
            ymd = None
        works.append({
            "orcid_put_code": best["put-code"],
            "orcid_type": best["type"],
            "title": clean_title(best["title"]["title"]["value"]),
            "journal": (best.get("journal-title") or {}).get("value"),
            "date": ymd,
            "doi": (ids.get("doi") or "").strip() or None,
            "pmid": ids.get("pmid"),
            "arxiv": ids.get("arxiv"),
        })
    return works


def crossref(doi):
    d = get_json("https://api.crossref.org/works/" + urllib.parse.quote(doi))
    return d and d.get("message")


def datacite(doi):
    d = get_json("https://api.datacite.org/dois/" + urllib.parse.quote(doi, safe=""))
    return d and d.get("data", {}).get("attributes")


def europepmc(doi=None, pmid=None):
    if pmid:
        q = f"EXT_ID:{pmid} AND SRC:MED"
    elif doi:
        q = f'DOI:"{doi}"'
    else:
        return None
    url = ("https://www.ebi.ac.uk/europepmc/webservices/rest/search?format=json&resultType=core&query="
           + urllib.parse.quote(q))
    d = get_json(url)
    res = (d or {}).get("resultList", {}).get("result", [])
    return res[0] if res else None


# ---------------------------------------------------------------- enrich

def enrich(w):
    doi, pmid = w["doi"], w["pmid"]
    server = preprint_server(doi, w["journal"])
    rec = {
        "title": w["title"], "authors": "", "journal": w["journal"], "volume": "", "issue": "",
        "pages": "", "date": w["date"], "doi": doi, "pmid": pmid,
        "preprint": bool(server) or w["orcid_type"] in ("preprint", "working-paper"),
        "orcid_type": w["orcid_type"], "orcid_put_code": w["orcid_put_code"], "sources": ["orcid"],
    }
    e = europepmc(doi=doi, pmid=pmid)
    if not e and pmid and doi:
        e = europepmc(doi=doi)
    if e:
        rec["sources"].append("europepmc")
        rec["title"] = clean_title(e.get("title")) or rec["title"]
        rec["authors"] = (e.get("authorString") or "").rstrip(".")
        rec["pmid"] = rec["pmid"] or e.get("pmid")
        rec["doi"] = rec["doi"] or e.get("doi") or None
        ji = e.get("journalInfo") or {}
        rec["journal"] = rec["journal"] or (ji.get("journal") or {}).get("title")
        rec["volume"] = ji.get("volume") or ""
        rec["issue"] = ji.get("issue") or ""
        rec["pages"] = e.get("pageInfo") or ""
        if e.get("pubYear") and not rec["date"]:
            rec["date"] = [int(e["pubYear"]), 1, 1]
    doi = rec["doi"]
    if doi and not doi.lower().startswith("10.48550/"):
        c = crossref(doi)
        if c:
            rec["sources"].append("crossref")
            if not e:
                rec["title"] = clean_title((c.get("title") or [None])[0]) or rec["title"]
            rec["authors"] = rec["authors"] or crossref_authors(c)
            ct = (c.get("container-title") or [None])[0]
            if c.get("type") == "posted-content":
                rec["preprint"] = True
                inst = (c.get("institution") or [{}])[0].get("name")
                ct = server or inst or ct
            rec["journal"] = ct or rec["journal"]
            rec["volume"] = c.get("volume") or rec["volume"]
            rec["issue"] = c.get("issue") or rec["issue"]
            rec["pages"] = c.get("page") or c.get("article-number") or rec["pages"]
            for key in ("published-print", "published-online", "issued", "posted"):
                dp = date_parts(c.get(key))
                if dp:
                    rec["date"] = dp
                    break
    elif doi:
        dc = datacite(doi)
        if dc:
            rec["sources"].append("datacite")
            rec["title"] = clean_title((dc.get("titles") or [{}])[0].get("title")) or rec["title"]
            names = []
            for cr in dc.get("creators", []):
                if cr.get("familyName"):
                    names.append(f"{cr['familyName']} {initials(cr.get('givenName', ''))}".strip())
                elif cr.get("name"):
                    names.append(cr["name"])
            rec["authors"] = rec["authors"] or ", ".join(names)
            if dc.get("publicationYear") and not rec["date"]:
                rec["date"] = [int(dc["publicationYear"]), 1, 1]
    if w["orcid_type"] == "dissertation-thesis":
        rec["authors"] = rec["authors"] or OWNER
        rec["journal"] = rec["journal"] or "PhD thesis"
    if rec["preprint"]:
        rec["journal"] = server or rec["journal"] or "Preprint"
        rec["volume"] = rec["issue"] = rec["pages"] = ""
    if rec["journal"]:
        rec["journal"] = html.unescape(rec["journal"]).strip().rstrip(".")
    return rec


# ---------------------------------------------------------------- dedupe

def is_override_hidden(r, hide):
    if r.get("doi") and r["doi"].lower() in hide:
        return True
    t = norm_title(r.get("title"))
    return any(h.startswith("title:") and t.startswith(norm_title(h[6:])) for h in hide)


def auto_hide(records, hide):
    """Mark posters, corrections, duplicates and superseded preprints as hidden."""
    for r in records:
        if is_override_hidden(r, hide):
            r["hidden"] = "overrides.json"
        elif r["orcid_type"] in SKIP_TYPES:
            r["hidden"] = f"type {r['orcid_type']}"
        elif CORRECTION_RE.match(r["title"] or ""):
            r["hidden"] = "correction/erratum"
    live = [r for r in records if not r.get("hidden")]
    for i, a in enumerate(live):
        if a.get("hidden"):
            continue
        for b in live[i + 1:]:
            if b.get("hidden"):
                continue
            ratio = difflib.SequenceMatcher(None, norm_title(a["title"]), norm_title(b["title"])).ratio()
            if ratio < 0.9:
                continue
            # keep: published over preprint, then the one with a PMID, then more metadata
            score = lambda r: (not r["preprint"], bool(r["pmid"]), bool(r["authors"]), bool(r["volume"]))
            keep, drop = (a, b) if score(a) >= score(b) else (b, a)
            drop["hidden"] = ("preprint of " if drop["preprint"] and not keep["preprint"] else "duplicate of ") \
                + (keep["doi"] or keep["title"][:60])
            if drop is a:
                break
    # A preprint whose title changed on publication: same first author, similar
    # title, and a published paper dated 0-3 years after the preprint.
    live = [r for r in records if not r.get("hidden")]
    for pre in [r for r in live if r["preprint"]]:
        fa = first_author(pre)
        if not fa or not pre.get("date"):
            continue
        best, best_ratio = None, 0.0
        for pub in live:
            if pub["preprint"] or pub.get("hidden") or first_author(pub) != fa or not pub.get("date"):
                continue
            if not 0 <= pub["date"][0] - pre["date"][0] <= 3:
                continue
            ratio = difflib.SequenceMatcher(None, norm_title(pre["title"]), norm_title(pub["title"])).ratio()
            if ratio > best_ratio:
                best, best_ratio = pub, ratio
        if best and best_ratio >= 0.6:
            pre["hidden"] = f"preprint of {best['doi'] or best['title'][:60]} (title match {best_ratio:.2f})"
            print(f"  hiding preprint {pre['doi']} as earlier version of {best['doi']} "
                  f"(similarity {best_ratio:.2f}) - add its DOI to 'show' in overrides.json if wrong")


def first_author(r):
    a = (r.get("authors") or "").split(",")[0].strip()
    return a.split(" ")[0].lower() if a else None


def main():
    overrides = {}
    if os.path.isfile(OVERRIDES):
        with open(OVERRIDES, encoding="utf-8") as f:
            overrides = json.load(f)
    replace_doi = {k.lower(): v for k, v in overrides.get("replace_doi", {}).items()}

    previous = {}
    if os.path.isfile(OUT):
        with open(OUT, encoding="utf-8") as f:
            for r in json.load(f).get("publications", []):
                previous[r["orcid_put_code"]] = r

    works = orcid_works()
    print(f"ORCID: {len(works)} works")
    def one(w):
        if w["doi"] and w["doi"].lower() in replace_doi:
            w["doi"] = replace_doi[w["doi"].lower()]
        try:
            rec = enrich(w)
        except Exception as ex:  # keep last good copy if a lookup fails
            prev = previous.get(w["orcid_put_code"])
            print(f"  warning: lookup failed for {w['doi'] or w['title'][:50]} ({ex}); "
                  f"{'using previous data' if prev else 'using ORCID data only'}")
            rec = prev or {**w, "authors": "", "volume": "", "issue": "", "pages": "",
                           "preprint": bool(preprint_server(w['doi'], w['journal'])), "sources": ["orcid"]}
            rec.pop("hidden", None)
        return rec

    with ThreadPoolExecutor(max_workers=6) as pool:
        records = list(pool.map(one, works))
    hide = [h if h.startswith("title:") else h.lower() for h in overrides.get("hide", [])]
    auto_hide(records, hide)
    records.sort(key=lambda r: (r["date"] or [0, 0, 0]), reverse=True)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    tmp = OUT + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"orcid": ORCID, "publications": records}, f, indent=1, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, OUT)
    shown = sum(1 for r in records if not r.get("hidden"))
    print(f"Wrote {OUT}: {len(records)} records, {shown} listed, {len(records) - shown} auto-hidden")


if __name__ == "__main__":
    sys.exit(main())
