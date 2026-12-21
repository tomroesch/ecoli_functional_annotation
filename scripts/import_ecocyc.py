"""Seed (or refresh) the database from an EcoCyc flat-file release.

Usage:  python scripts/import_ecocyc.py databases/ecocyc/30.0/data

Reads genes.dat, proteins.dat, rnas.dat, enzrxns.dat, regulation.dat, classes.dat,
pubs.dat, ecocyc.gaf and version.dat and writes data/genes.tsv, data/evidence.tsv,
data/ecocyc_references.tsv and data/go_terms.tsv (names of the GO terms used). Evidence rows that were curated from
new literature or typed by this project (sources 'literature', 'ecocyc_typed') are kept, so importing a newer EcoCyc
release never loses our own work. Run scripts/summarize.py afterwards.
"""
import collections
import os
import re
import sys

import common as C


def frames(path):
    """Yield one dict per frame in a Pathway Tools attribute-value file."""
    rec = {}
    with open(path, encoding="latin-1") as fh:
        for line in fh:
            if line.startswith("#"):
                continue
            line = line.rstrip("\n")
            if line == "//":
                if rec:
                    yield rec
                rec = {}
            elif line.startswith("/"):
                key = rec.get("_last")
                if key:  # continuation of a multi-line value (e.g. COMMENT)
                    rec[key][-1] += " " + line[1:]
            else:
                m = re.match(r"^(\S+) - (.*)$", line)
                if m:
                    rec.setdefault(m.group(1), []).append(m.group(2))
                    rec["_last"] = m.group(1)


def strip_html(s):
    return re.sub(r"<[^>]+>", "", s or "")


def version(datadir):
    for line in open(os.path.join(datadir, "version.dat"), encoding="latin-1"):
        if line.startswith("VERSION"):
            return line.split("\t")[1].strip()
    return "?"


def main(datadir):
    ver = version(datadir)
    pubs = {}  # EcoCyc citation id -> (pmid, year)
    for f in frames(os.path.join(datadir, "pubs.dat")):
        pid = f["UNIQUE-ID"][0].replace("PUB-", "")
        pubs[pid] = (f.get("PUBMED-ID", [""])[0], f.get("YEAR", [""])[0])

    products = {}
    for fn in ("proteins.dat", "rnas.dat"):
        for f in frames(os.path.join(datadir, fn)):
            products[f["UNIQUE-ID"][0]] = f

    genes, evidence, product_to_gene = [], [], {}
    pmids_per_gene = collections.defaultdict(set)

    def add_citations(gid, frame, where="", aspect="-", summaries=True):
        """Evidence-coded citations of a frame become evidence rows; papers cited in
        its curator summary (COMMENT) become 'ecocyc_summary' rows (code TAS)."""
        where = where or f"EcoCyc {ver} citation"
        for c in frame.get("CITATIONS", []):
            parts = c.strip('"').split(":")
            pmid, year = pubs.get(parts[0], (parts[0] if parts[0].isdigit() else "", ""))
            if pmid:
                pmids_per_gene[gid].add(pmid)
            code = parts[1] if len(parts) > 1 else ""
            cat = C.category_for(code) if code else ""
            if cat:
                evidence.append({"gene_id": gid, "source": "ecocyc", "evidence_code": code,
                                 "category": cat, "aspect": aspect, "term": "",
                                 "reference": f"PMID:{pmid}" if pmid else parts[0],
                                 "date": year, "note": where})
        if not summaries:
            return
        for txt in frame.get("COMMENT", []):
            for block in re.findall(r"\|CITS:\s*([^|]*)\|", txt):
                for pid in re.findall(r"\[([^\]]+)\]", block):
                    pmid, year = pubs.get(pid, (pid if pid.isdigit() else "", ""))
                    if pmid:
                        pmids_per_gene[gid].add(pmid)
                        evidence.append({"gene_id": gid, "source": "ecocyc_summary",
                                         "evidence_code": "TAS", "category": "author_statement",
                                         "aspect": "-", "term": "", "reference": f"PMID:{pmid}",
                                         "date": year,
                                         "note": f"cited in the EcoCyc {ver} curator summary"})

    for g in frames(os.path.join(datadir, "genes.dat")):
        gid = g.get("ACCESSION-1", [g["UNIQUE-ID"][0]])[0]
        prod_ids = g.get("PRODUCT", [])
        prod = products.get(prod_ids[0], {}) if prod_ids else {}
        char = g.get("CHARACTERIZATION", [""])[0].strip(":").lower().replace("-", "_")
        char = {"partial": "partial", "well_characterized": "well_characterized",
                "uncharacterized": "uncharacterized"}.get(char, "not_classified")
        genes.append({
            "gene_id": gid,
            "symbol": g.get("COMMON-NAME", [gid])[0],
            "synonyms": ";".join(g.get("SYNONYMS", [])),
            "ecocyc_id": g["UNIQUE-ID"][0],
            "gene_type": g["TYPES"][0],
            "product": strip_html(prod.get("COMMON-NAME", [""])[0]),
            "ecocyc_class": char,
        })
        for p in prod_ids:
            product_to_gene[p] = gid
            if p in products:
                add_citations(gid, products[p])
        add_citations(gid, g)

    # Protein complexes, enzymatic reactions and regulatory interactions: their
    # evidence belongs to every gene whose product is a subunit.
    memo = {}

    def genes_of(fid, depth=0):
        if fid in product_to_gene:
            return {product_to_gene[fid]}
        if fid in memo or depth > 10:
            return memo.get(fid, set())
        out = set()
        for comp in products.get(fid, {}).get("COMPONENTS", []):
            out |= genes_of(comp.strip(), depth + 1)
        memo[fid] = out
        return out

    for fid, f in products.items():
        if fid not in product_to_gene:
            for gid in genes_of(fid):
                add_citations(gid, f, f"EcoCyc {ver} complex {fid}")
    for fn, aspect, label in (("enzrxns.dat", "F", "enzymatic reaction"),
                              ("regulation.dat", "-", "regulation")):
        for f in frames(os.path.join(datadir, fn)):
            for key in ("ENZYME", "REGULATOR"):
                for fid in f.get(key, []):
                    for gid in genes_of(fid.strip()):
                        add_citations(gid, f, f"EcoCyc {ver} {label} {f['UNIQUE-ID'][0]}",
                                      aspect, summaries=False)

    # GO annotations (GAF 2.2). Column 2 is the gene product's (or complex's) EcoCyc id.
    with open(os.path.join(datadir, "ecocyc.gaf"), encoding="latin-1") as fh:
        for line in fh:
            if line.startswith("!"):
                continue
            col = line.rstrip("\n").split("\t")
            if len(col) < 15 or "NOT" in col[3]:
                continue
            gids = genes_of(col[1])
            if not gids:
                bnum = [s for s in col[10].split("|") if re.fullmatch(r"b\d{4}", s)]
                gids = set(bnum[:1])
            for gid in gids:
                for ref in col[5].split("|"):
                    if ref.startswith("PMID:"):
                        pmids_per_gene[gid].add(ref[5:])
                evidence.append({"gene_id": gid, "source": "ecocyc_go", "evidence_code": col[6],
                                 "category": C.category_for(col[6]), "aspect": col[8],
                                 "term": col[4], "reference": col[5], "date": col[13][:4],
                                 "note": f"EcoCyc {ver} GAF"})

    # Keep evidence curated by this project (new literature, typed EcoCyc citations).
    kept = [r for r in C.read_tsv(C.EVIDENCE_TSV) if r["source"] in C.CURATED]
    evidence = [e for e in evidence if e["category"]]
    seen, unique = set(), []
    for e in evidence + kept:
        key = tuple(e[c] for c in C.EVIDENCE_COLS[:7])
        if key not in seen:
            seen.add(key)
            unique.append(e)

    old = {g["gene_id"]: g for g in C.read_tsv(C.GENES_TSV)}
    for g in genes:
        g["n_ecocyc_pubs"] = len(pmids_per_gene[g["gene_id"]])
        g["class_changed"] = old.get(g["gene_id"], {}).get("class_changed", "")

    C.write_tsv(C.GENES_TSV, genes, C.GENE_COLS)
    refs = [{"gene_id": g["gene_id"], "pmid": p} for g in genes
            for p in sorted(pmids_per_gene[g["gene_id"]], key=int)]
    C.write_tsv(C.ECOCYC_REFS_TSV, refs, ["gene_id", "pmid"])
    C.write_tsv(C.EVIDENCE_TSV, unique, C.EVIDENCE_COLS)
    used = {e["term"] for e in unique if e["term"].startswith("GO:")}
    names = []
    for f in frames(os.path.join(datadir, "classes.dat")):
        gid = f["UNIQUE-ID"][0]
        if gid in used:
            names.append({"term": gid, "name": strip_html(f.get("COMMON-NAME", [""])[0])})
    C.write_tsv(C.GO_TERMS_TSV, sorted(names, key=lambda r: r["term"]), ["term", "name"])
    state = C.read_state()
    state["ecocyc_version"] = ver
    C.write_state(state)
    print(f"EcoCyc {ver}: {len(genes)} genes, {len(unique)} evidence rows "
          f"({len(kept)} kept from literature curation)")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "databases/ecocyc/30.0/data")
