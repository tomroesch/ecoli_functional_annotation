"""Find new papers and preprints that mention E. coli K-12 genes.

Source: Europe PMC (covers PubMed/MEDLINE, PubMed Central and preprint servers
such as bioRxiv). No API key is needed.

Three modes:
  abstracts  Every record with "coli" in its title or abstract that Europe PMC
             indexed since the last run; gene names are matched in title and
             abstract. One paged query. Run daily. Using the index date (not the
             publication date) means papers that are indexed late are still caught.
  fulltext   For each uncharacterized gene, ask Europe PMC's full-text index for
             records *published* in the last 7 days that name the gene together
             with "coli". Finds genes mentioned only in results or tables.
             About 700 queries. Run weekly.
  backfill   The same full-text search over an older period, in chunks. Continues
             the backfill recorded in data/state.json ("fulltext_backfill") for at
             most --max-minutes, then stops and resumes on the next run. Does
             nothing when no backfill is pending. Run daily until finished.

Usage:
  python scripts/scan_literature.py abstracts [--since YYYY-MM-DD] [--until YYYY-MM-DD]
  python scripts/scan_literature.py fulltext  [--since YYYY-MM-DD] [--until YYYY-MM-DD]
  python scripts/scan_literature.py backfill  [--max-minutes 40]

New hits are added to data/literature.tsv with status 'new' (needs review),
'mention' (only well-characterized genes matched; kept for counts, not reviewed)
or 'in_ecocyc' (EcoCyc already cites this paper for every matched y-ome gene;
see data/ecocyc_references.tsv).
"""
import argparse
import concurrent.futures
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
FULLTEXT_SKIP = {"yjbH", "ynbG", "naRNA1", "orzP"}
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


def fulltext_hits(genes, span, first, deadline, rows, failed):
    """Query the full-text index gene by gene; return the index reached."""
    def query_gene(g):
        names = {g["symbol"]} | ({g["gene_id"]} if re.fullmatch(r"b\d{4}", g["gene_id"]) else set())
        names = [x for x in names if len(x) >= 4 and re.fullmatch(r"[A-Za-z0-9_]+", x)]
        if not names:
            return []
        q = "(" + " OR ".join(f'"{x}"' for x in names) + f') AND "coli" AND {span}'
        try:
            return [record_row(rec, {g["gene_id"]}, {g["symbol"]}, "fulltext")
                    for rec in europepmc(q, result_type="lite")]
        except Exception as exc:  # skip this gene, keep going
            failed.append(g["symbol"])
            print(f"  {g['symbol']}: gave up ({exc})", file=sys.stderr)
            return []

    i = first
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        while i < len(genes) and time.time() < deadline:
            for hits in pool.map(query_gene, genes[i:i + 30]):
                rows.extend(hits)
            i = min(i + 30, len(genes))
            print(f"  {i}/{len(genes)} genes queried, {len(rows)} hits", flush=True)
    return i


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=["abstracts", "fulltext", "backfill"])
    ap.add_argument("--since")
    ap.add_argument("--until")
    ap.add_argument("--max-minutes", type=float, default=40,
                    help="backfill only: stop after this long and resume on the next run (default 40)")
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
        fulltext_hits(unchar, span, 0, float("inf"), rows, failed)
        state["last_fulltext_scan"] = until
        print(f"fulltext published {since}..{until}: {len(unchar)} uncharacterized genes, {len(rows)} hits")

    else:  # backfill
        job = state.get("fulltext_backfill")
        if not job:
            print("no full-text backfill pending")
            return
        span = f"FIRST_PDATE:[{job['since']} TO {job['until']}]"
        deadline = time.time() + 60 * args.max_minutes
        i = fulltext_hits(unchar, span, job["next"], deadline, rows, failed)
        if i < len(unchar):
            job["next"] = i
            print(f"backfill paused at gene {i} of {len(unchar)}; continues next run")
        else:
            state.pop("fulltext_backfill")
            print("backfill finished")

    if failed:
        print(f"  {len(failed)} genes failed: {' '.join(failed)}")
    literature, added = merge(C.read_tsv(C.LITERATURE_TSV), rows, genes_by_id, cited)
    literature.sort(key=lambda r: (r["first_seen"], r["pub_date"]), reverse=True)
    C.write_tsv(C.LITERATURE_TSV, literature, C.LITERATURE_COLS)
    C.write_state(state)
    print(f"{added} new papers added; literature.tsv now has {len(literature)} papers")


if __name__ == "__main__":
    main()
