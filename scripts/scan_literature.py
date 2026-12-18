"""Find new papers and preprints that mention E. coli K-12 genes.

Source: Europe PMC (covers PubMed/MEDLINE, PubMed Central and preprint servers
such as bioRxiv). No API key is needed.

Two modes:
  abstracts  Every record with "coli" in its title or abstract that Europe PMC
             indexed since the last run; gene names are matched case-sensitively in
             title and abstract. One paged query. Run daily. Using the index date
             (not the publication date) means papers indexed late are still caught.
  fulltext   For each uncharacterized gene, ask Europe PMC's full-text index for
             records *published* in the last 7 days that name the gene and mention
             "coli" in title or abstract. Europe PMC's search ignores letter case
             ("yeaR" also finds "year"), so every hit is then checked
             case-sensitively against the paper's title, abstract and open full
             text from NCBI PubMed/PMC; only confirmed hits are kept (preprints,
             which have no PubMed record, are covered by the abstracts mode).
             Run weekly.

Usage:
  python scripts/scan_literature.py abstracts [--since YYYY-MM-DD] [--until YYYY-MM-DD]
  python scripts/scan_literature.py fulltext  [--since YYYY-MM-DD] [--until YYYY-MM-DD]

New hits are added to data/literature.tsv with status 'new' (needs review),
'mention' (only well-characterized genes matched; kept for counts, not reviewed)
or 'in_ecocyc' (EcoCyc already cites this paper for every matched y-ome gene;
see data/ecocyc_references.tsv).
"""
import argparse
import concurrent.futures
import threading
import datetime as dt
import html
import json
import re
import sys
import time
import urllib.parse
import urllib.request

import common as C

API = "https://www.ebi.ac.uk/europepmc/webservices/rest/search"

# Gene symbols that are also ordinary words or common abbreviations in lower case.
AMBIGUOUS = set("""add ahr apt bax can cdh cho def eco era flu ftp gpt gut lit map mug pal php
rem rep rho rna sad spy tag tam tap tar tas ves ivy maa""".split())
# Skipped in the (case-insensitive) full-text search: names shared with other species
# or common terms (Bacillus YjbH; "YNBG" yeast medium; ...). Abstract matching still applies.
FULLTEXT_SKIP = {"yjbH", "ynbG", "naRNA1", "orzP", "yeaR", "ninE"}  # yeaR = "year", ninE = "nine"
# A gene whose full-text query returns more hits than this in one window is almost
# certainly matching an ordinary word; it is skipped and reported (add it above).
MAX_FULLTEXT_HITS = 300
EUTILS = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi"
# Typing and detection markers: papers naming only these y-ome genes are counted
# ('mention') but not queued for review (phylogroup PCR, STEC detection, QRDR typing).
MARKERS = {"yjaA", "yaiO", "yecE", "phoE", "parE"}
STANDARD = re.compile(r"[a-z]{3}[A-Z][A-Za-z0-9]*")  # standard gene-name form, e.g. ycfD


def europepmc(query, result_type="core"):
    """Yield every record for a query, following Europe PMC's cursor paging."""
    cursor = "*"
    while True:
        params = {"query": query, "format": "json", "pageSize": 1000,
                  "resultType": result_type, "cursorMark": cursor}
        url = API + "?" + urllib.parse.urlencode(params)
        for attempt in range(5):
            try:
                with urllib.request.urlopen(url, timeout=120) as r:
                    data = json.load(r)
                break
            except Exception as exc:  # network hiccup: wait and retry
                if attempt == 4:
                    raise
                print(f"  retry after error: {exc}", file=sys.stderr)
                time.sleep(5 * (attempt + 1))
        results = data.get("resultList", {}).get("result", [])
        yield from results
        nxt = data.get("nextCursorMark")
        if not results or not nxt or nxt == cursor:
            return
        cursor = nxt
        time.sleep(0.2)


def gene_matcher(genes):
    """Map every usable gene name (and protein-style form) to its gene ids."""
    token_genes, primary = {}, {}
    for g in genes:
        names = [(g["symbol"], True)] + [(s, False) for s in g["synonyms"].split(";") if s]
        if re.fullmatch(r"b\d{4}", g["gene_id"]):
            names.append((g["gene_id"], True))
        for name, is_primary in names:
            name = re.sub(r"<[^>]+>", "", name)
            if len(name) < 3 or name.lower() in AMBIGUOUS or not re.fullmatch(r"[A-Za-z0-9_\-']+", name):
                continue
            if not is_primary and not STANDARD.fullmatch(name):
                continue  # old names like 'ins', 'cat', 'gut' match ordinary words
            forms = [name]
            if STANDARD.fullmatch(name):  # yciX -> also protein form YciX
                forms.append(name[0].upper() + name[1:])
            for f in forms:
                # a primary symbol wins over another gene's old synonym
                if f in primary and primary[f] and not is_primary:
                    continue
                if is_primary and f in token_genes and not primary.get(f):
                    token_genes[f] = set()
                token_genes.setdefault(f, set()).add(g["gene_id"])
                primary[f] = primary.get(f) or is_primary
    return token_genes


WORD = re.compile(r"[A-Za-z0-9_\-']+")


def find_genes(text, token_genes):
    """Return the gene-name tokens that occur as whole words in text."""
    return {w for w in WORD.findall(text) if w in token_genes}


def record_row(rec, gene_ids, symbols, where):
    pid = f'{rec.get("source", "")}:{rec.get("id", "")}'
    title = re.sub(r"<[^>]+>", "", html.unescape(rec.get("title", "")))
    journal = (rec.get("journalInfo", {}) or {}).get("journal", {}).get("title", "") \
        or rec.get("journalTitle", "") or rec.get("bookOrReportDetails", {}).get("publisher", "") \
        or ("preprint" if rec.get("source") == "PPR" else "")
    return {"paper_id": pid, "pmid": rec.get("pmid", ""), "doi": rec.get("doi", ""),
            "title": title, "journal": journal,
            "pub_date": rec.get("firstPublicationDate", rec.get("pubYear", "")),
            "first_seen": C.TODAY, "matched_genes": ";".join(sorted(gene_ids)),
            "matched_symbols": ";".join(sorted(symbols)), "matched_in": where}


def merge(existing, new_rows, genes_by_id, cited):
    """Add new rows; for papers already present, add newly matched genes."""
    by_id = {r["paper_id"]: r for r in existing}
    added = 0
    for row in new_rows:
        old = by_id.get(row["paper_id"])
        if old:
            g = set(filter(None, old["matched_genes"].split(";"))) | set(row["matched_genes"].split(";"))
            s = set(filter(None, old["matched_symbols"].split(";"))) | set(row["matched_symbols"].split(";"))
            w = set(old["matched_in"].split(";")) | {row["matched_in"]}
            old.update(matched_genes=";".join(sorted(g)), matched_symbols=";".join(sorted(s)),
                       matched_in=";".join(sorted(filter(None, w))))
            row = old
        else:
            by_id[row["paper_id"]] = row
            added += 1
        classes = [genes_by_id[g]["class"] or genes_by_id[g]["ecocyc_class"]
                   for g in row["matched_genes"].split(";") if g in genes_by_id]
        row["priority"] = next((c for c in ("uncharacterized", "partial", "well_characterized")
                                if c in classes), "not_classified")
        if row.get("status") in ("", None, "new", "mention", "in_ecocyc"):
            yome = [g for g in row["matched_genes"].split(";")
                    if (genes_by_id.get(g, {}).get("class") or genes_by_id.get(g, {}).get("ecocyc_class")) in C.YOME
                    and genes_by_id.get(g, {}).get("symbol") not in MARKERS]
            if row["pmid"] and yome and all(row["pmid"] in cited.get(g, ()) for g in yome):
                row["status"] = "in_ecocyc"
            else:
                row["status"] = "new" if yome else "mention"
    return list(by_id.values()), added


def fulltext_hits(genes, span, rows, failed):
    """Query the full-text index gene by gene, adding candidate rows to rows."""
    def query_gene(g):
        names = {g["symbol"]} | ({g["gene_id"]} if re.fullmatch(r"b\d{4}", g["gene_id"]) else set())
        names = [x for x in names if len(x) >= 4 and re.fullmatch(r"[A-Za-z0-9_]+", x)]
        if not names:
            return []
        q = "(" + " OR ".join(f'"{x}"' for x in names) + f') AND (TITLE:"coli" OR ABSTRACT:"coli") AND {span}'
        try:
            hits = []
            for rec in europepmc(q, result_type="lite"):
                row = record_row(rec, {g["gene_id"]}, {g["symbol"]}, "fulltext")
                row["_pmcid"] = rec.get("pmcid", "")
                hits.append(row)
                if len(hits) > MAX_FULLTEXT_HITS:
                    print(f"  {g['symbol']}: over {MAX_FULLTEXT_HITS} hits, probably an ordinary word;"
                          f" skipped (add it to FULLTEXT_SKIP)")
                    return []
            return hits
        except Exception as exc:  # skip this gene, keep going
            failed.append(g["symbol"])
            print(f"  {g['symbol']}: gave up ({exc})", file=sys.stderr)
            return []

    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        for i, hits in enumerate(pool.map(query_gene, genes), 1):
            rows.extend(hits)
            if i % 100 == 0:
                print(f"  {i}/{len(genes)} genes queried, {len(rows)} hits", flush=True)


_ncbi_lock, _ncbi_last = threading.Lock(), [0.0]


def ncbi_fetch(db, ids):
    """Fetch PubMed or PMC records as XML text from NCBI (max 3 requests/s)."""
    data = urllib.parse.urlencode({"db": db, "id": ",".join(ids), "retmode": "xml"}).encode()
    for attempt in range(4):
        with _ncbi_lock:
            time.sleep(max(0.0, 0.4 - (time.time() - _ncbi_last[0])))
            _ncbi_last[0] = time.time()
        try:
            with urllib.request.urlopen(EUTILS, data=data, timeout=120) as r:
                return r.read().decode("utf-8", "replace")
        except Exception as exc:
            if attempt == 3:
                print(f"  NCBI {db} fetch failed: {exc}", file=sys.stderr)
                return ""
            time.sleep(5 * (attempt + 1))


def words(xml):
    """The set of words in an XML/HTML text, case preserved."""
    return set(WORD.findall(html.unescape(re.sub(r"<[^>]+>", " ", xml))))


def gene_forms(g):
    """Exact spellings accepted for a gene: symbol, protein form (YciX), b-number."""
    forms = {g["symbol"], g["gene_id"]}
    if STANDARD.fullmatch(g["symbol"]):
        forms.add(g["symbol"][0].upper() + g["symbol"][1:])
    return forms


def verify_rows(rows, genes_by_id):
    """Keep only the genes of each row that appear, with exact letter case, in the
    paper's title/abstract (PubMed) or open full text (PMC), in papers whose title or
    abstract mentions "coli" (so the paper is about E. coli, not only using it).
    Rows with no confirmed gene are dropped."""
    texts, pmc_of = {}, {}
    pmids = sorted({r["pmid"] for r in rows if r["pmid"]})
    for i in range(0, len(pmids), 200):
        xml = ncbi_fetch("pubmed", pmids[i:i + 200])
        for art in xml.split("<PubmedArticle>")[1:]:
            m = re.search(r"<PMID[^>]*>(\d+)</PMID>", art)
            if m:
                texts[m.group(1)] = words(art.split("<ReferenceList>")[0])
                pmc = re.search(r'<ArticleId IdType="pmc">(PMC\d+)</ArticleId>', art)
                if pmc:
                    pmc_of[m.group(1)] = pmc.group(1)

    def key(r):
        return r["pmid"] or r["paper_id"]

    def wanted(r):
        return {g for g in r["matched_genes"].split(";") if g in genes_by_id}

    about_coli = {k for k, t in texts.items() if "coli" in t}  # "coli" in PubMed title/abstract

    def found(r, text):
        if r["pmid"] and r["pmid"] not in about_coli:
            return set()  # E. coli only in the body (e.g. as cloning host): not about E. coli
        return {g for g in wanted(r) if gene_forms(genes_by_id[g]) & text}

    # papers still unconfirmed after the abstract: try the PMC full text
    need = {}
    for r in rows:
        k = key(r)
        if r["pmid"] and r["pmid"] not in about_coli:
            continue
        if found(r, texts.get(k, set())) != wanted(r):
            pmc = r.get("_pmcid") or pmc_of.get(r["pmid"], "") or \
                (r["paper_id"].split(":", 1)[1] if r["paper_id"].startswith("PMC:") else "")
            if pmc:
                need[pmc if pmc.startswith("PMC") else "PMC" + pmc] = k
    pmcs = sorted(need)
    for i in range(0, len(pmcs), 10):
        xml = ncbi_fetch("pmc", pmcs[i:i + 10])
        for art in re.split(r"<article[ >]", xml)[1:]:
            m = re.search(r'<article-id pub-id-type="pmc(?:id)?">(?:PMC)?(\d+)<', art)
            if m and "PMC" + m.group(1) in need:
                k = need["PMC" + m.group(1)]
                texts[k] = texts.get(k, set()) | words(art)

    confirmed = []
    for r in rows:
        ok = found(r, texts.get(key(r), set()))
        if ok:
            r["matched_genes"] = ";".join(sorted(ok))
            r["matched_symbols"] = ";".join(sorted(genes_by_id[g]["symbol"] for g in ok))
            confirmed.append(r)
    return confirmed


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=["abstracts", "fulltext"])
    ap.add_argument("--since")
    ap.add_argument("--until")
    args = ap.parse_args()

    genes = C.read_tsv(C.GENES_TSV)
    genes_by_id = {g["gene_id"]: g for g in genes}
    cited = {}  # gene_id -> PMIDs that EcoCyc already cites for that gene
    for r in C.read_tsv(C.ECOCYC_REFS_TSV):
        cited.setdefault(r["gene_id"], set()).add(r["pmid"])
    state = C.read_state()
    today = dt.date.today()
    until = args.until or C.TODAY
    rows, failed = [], []
    # Only uncharacterized genes are searched in full text: names of better-known genes
    # are reused too often (PCR markers, homologs in other species) for hits to be useful.
    unchar = [g for g in genes if (g["class"] or g["ecocyc_class"]) == "uncharacterized"
              and g["symbol"] not in FULLTEXT_SKIP]

    if args.mode == "abstracts":
        last = state.get("last_abstracts_scan")
        since = args.since or ((dt.date.fromisoformat(last) - dt.timedelta(days=3)).isoformat() if last
                               else (today - dt.timedelta(days=7)).isoformat())
        token_genes = gene_matcher(genes)
        n = 0
        for rec in europepmc(f'(TITLE:"coli" OR ABSTRACT:"coli") AND FIRST_IDATE:[{since} TO {until}]'):
            n += 1
            if n % 5000 == 0:
                print(f"  {n} records scanned", flush=True)
            text = html.unescape(rec.get("title", "") + " " + rec.get("abstractText", ""))
            hits = find_genes(re.sub(r"<[^>]+>", " ", text), token_genes)
            gids = set().union(*(token_genes[t] for t in hits)) if hits else set()
            if gids:
                rows.append(record_row(rec, gids, hits, "abstract"))
        state["last_abstracts_scan"] = until
        print(f"abstracts indexed {since}..{until}: {n} records scanned, {len(rows)} mention K-12 genes")

    elif args.mode == "fulltext":
        since = args.since or (today - dt.timedelta(days=7)).isoformat()
        span = f"FIRST_PDATE:[{since} TO {until}]"
        fulltext_hits(unchar, span, rows, failed)
        n_hits = len(rows)
        rows = verify_rows(rows, genes_by_id)
        state["last_fulltext_scan"] = until
        print(f"fulltext published {since}..{until}: {len(unchar)} uncharacterized genes, "
              f"{n_hits} hits, {len(rows)} confirmed case-sensitively")

    if failed:
        print(f"  {len(failed)} genes failed: {' '.join(failed)}")
    literature, added = merge(C.read_tsv(C.LITERATURE_TSV), rows, genes_by_id, cited)
    literature.sort(key=lambda r: (r["first_seen"], r["pub_date"]), reverse=True)
    C.write_tsv(C.LITERATURE_TSV, literature, C.LITERATURE_COLS)
    C.write_state(state)
    print(f"{added} new papers added; literature.tsv now has {len(literature)} papers")


if __name__ == "__main__":
    main()
