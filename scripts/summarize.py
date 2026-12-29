"""Recompute per-gene summaries, record the day's counts and write the website data.

Usage:  python scripts/summarize.py             (recompute everything)
        python scripts/summarize.py --backlog   (only print how many papers wait for review)
        python scripts/summarize.py --week      (only print what the last 7 days changed)
        python scripts/summarize.py --todo      (only list genes whose evidence needs work;
                                                 --todo-count prints just the number)

Run after any change to data/evidence.tsv or data/literature.tsv (by a script or
by hand). It
  1. fills the summary columns of data/genes.tsv: evidence counts per category,
     best evidence for function, our class and the reason for it (rules in
     common.py), and the Ghatak et al. 2019 y-ome call for comparison,
  2. adds or replaces today's row in data/history.tsv,
  3. writes docs/data.json (overview, gene list, papers, reports) and
     docs/evidence.json (every evidence row per gene, for the gene pages).
"""
import collections
import datetime as dt
import glob
import json
import os
import sys

import common as C


def backlog():
    """Number of papers on y-ome genes still waiting for review."""
    return sum(p["status"] == "new" for p in C.read_tsv(C.LITERATURE_TSV))


def week():
    """One line on the last 7 days, all runs included (used for the weekly commit)."""
    start = (dt.date.today() - dt.timedelta(days=7)).isoformat()
    reviewed = sum(p["reviewed"] > start for p in C.read_tsv(C.LITERATURE_TSV)
                   if p["status"] in ("relevant", "not_relevant", "unclear"))
    changed = sum(g["class_changed"] > start for g in C.read_tsv(C.GENES_TSV))
    return f"{reviewed} papers reviewed, {changed} genes changed class in the last 7 days"


def main():
    if "--backlog" in sys.argv:
        print(backlog())
        return
    if "--week" in sys.argv:
        print(week())
        return
    if "--todo" in sys.argv or "--todo-count" in sys.argv:
        todo = C.evidence_todo(C.read_tsv(C.GENES_TSV), C.read_tsv(C.EVIDENCE_TSV))
        if "--todo-count" in sys.argv:
            print(len(todo))
        else:
            for g, task in todo:
                print(f"{task}\t{g['gene_id']}\t{g['symbol']}\t{g['ecocyc_class']}\t{g['product']}")
        return
    genes = C.read_tsv(C.GENES_TSV)
    evidence = C.read_tsv(C.EVIDENCE_TSV)
    literature = C.read_tsv(C.LITERATURE_TSV)
    state = C.read_state()
    for e in evidence:  # the category always follows from the evidence code
        e["category"] = C.category_for(e["evidence_code"])
    problems = C.validate(genes, evidence, literature)
    if problems:
        print("Fix these rows, then run summarize.py again:\n  " + "\n  ".join(problems))
        raise SystemExit(1)
    C.write_tsv(C.EVIDENCE_TSV, evidence, C.EVIDENCE_COLS)

    ev_by_gene = collections.defaultdict(list)
    for e in evidence:
        ev_by_gene[e["gene_id"]].append(e)
    open_papers = collections.Counter()
    for p in literature:
        if p["status"] in ("new", "relevant", "unclear"):
            for g in filter(None, p["matched_genes"].split(";")):
                open_papers[g] += 1

    ghatak = {r["locus_tag"]: r["yome"] for r in C.read_tsv(C.GHATAK_TSV)}
    ghatak_label = {"yes": "y-ome", "no": "annotated", "excluded": "excluded"}
    differs, decisive = 0, {}
    for g in genes:
        rows = ev_by_gene[g["gene_id"]]
        counts = collections.Counter(r["category"] for r in rows)
        for c in C.CATEGORIES:
            g["n_" + c] = counts.get(c, 0)
        g["n_new_evidence"] = sum(r["source"] in C.CURATED for r in rows)
        g["n_new_papers"] = open_papers.get(g["gene_id"], 0)
        g["best_function_evidence"] = C.best_category(rows)
        g["ghatak_2019"] = ghatak_label.get(ghatak.get(g["gene_id"]), "not listed")
        if g["ecocyc_class"] in C.CLASSES:
            cls, reason, dec = C.classify(rows)
            if g["class"] and cls != g["class"]:
                g["class_changed"] = C.TODAY
            g["class"], g["class_reason"] = cls, reason
            decisive[g["gene_id"]] = {id(r) for r in dec}
            differs += cls != g["ecocyc_class"]
        else:  # pseudogenes and other genes EcoCyc does not classify
            g["class"], g["class_reason"] = "not_classified", "not classified by EcoCyc (e.g. pseudogene)"
    C.write_tsv(C.GENES_TSV, genes, C.GENE_COLS)

    classified = [g for g in genes if g["class"] in C.CLASSES]
    n = collections.Counter(g["class"] for g in classified)
    total = len(classified)
    today = {
        "date": C.TODAY, "ecocyc_version": state.get("ecocyc_version", ""),
        "classified_genes": total, "well_characterized": n["well_characterized"],
        "partial": n["partial"], "uncharacterized": n["uncharacterized"],
        "yome_pct": round(100 * (n["partial"] + n["uncharacterized"]) / total, 1),
        "uncharacterized_pct": round(100 * n["uncharacterized"] / total, 1),
        "papers_tracked": sum(p["status"] != "mention" for p in literature),
        "papers_reviewed": sum(p["status"] in ("relevant", "not_relevant", "unclear") for p in literature),
        "differs_from_ecocyc": differs,
        "backlog": backlog(),
    }
    history = [h for h in C.read_tsv(C.HISTORY_TSV) if h["date"] != C.TODAY] + [today]
    for h in history:  # column renamed on 2026-12-21
        h.setdefault("differs_from_ecocyc", h.get("genes_upgraded", ""))
    history.sort(key=lambda h: h["date"])
    C.write_tsv(C.HISTORY_TSV, history, C.HISTORY_COLS)

    write_site_data(genes, evidence, literature, history, state, ev_by_gene, decisive)
    print(f"{total} classified genes: {n['well_characterized']} well, {n['partial']} partial, "
          f"{n['uncharacterized']} uncharacterized ({today['uncharacterized_pct']}%); "
          f"{differs} differ from EcoCyc {state.get('ecocyc_version', '')}")


def write_site_data(genes, evidence, literature, history, state, ev_by_gene, decisive):
    gene_cols = ["gene_id", "symbol", "product", "gene_type", "ecocyc_id", "class", "ecocyc_class",
                 "ghatak_2019", "class_reason", "best_function_evidence"] + \
                ["n_" + c for c in C.CATEGORIES] + \
                ["n_ecocyc_pubs", "n_new_papers", "n_new_evidence", "class_changed"]
    profile = {cls: collections.Counter() for cls in C.CLASSES}
    for g in genes:
        if g["class"] in profile:
            profile[g["class"]][g["best_function_evidence"]] += 1
    compare = collections.Counter((g["class"], g["ecocyc_class"], g["ghatak_2019"])
                                  for g in genes if g["class"] in C.CLASSES)
    papers = [p for p in literature if p["status"] != "mention"]
    reports = []
    for path in sorted(glob.glob(os.path.join(C.REPORTS, "20*.md")), reverse=True):
        with open(path, encoding="utf-8") as fh:
            reports.append({"name": os.path.basename(path), "markdown": fh.read()})
    todo = {g["gene_id"]: task for g, task in C.evidence_todo(genes, evidence)}
    data = {
        "generated": C.TODAY,
        "rules_version": C.RULES_VERSION, "rules_date": C.RULES_DATE,
        "todo": todo,
        "ecocyc_version": state.get("ecocyc_version", ""),
        "last_scans": {k: v for k, v in state.items() if k.startswith("last_")},
        "categories": C.CATEGORIES,
        "classes": C.CLASSES,
        "history": history,
        "evidence_profile": {k: dict(v) for k, v in profile.items()},
        "compare": [[a, b, c, n] for (a, b, c), n in sorted(compare.items())],
        "gene_cols": gene_cols,
        "genes": [[g[c] for c in gene_cols] for g in genes],
        "papers": [{k: p[k] for k in C.LITERATURE_COLS} for p in papers],
        "reports": reports,
    }
    os.makedirs(C.DOCS, exist_ok=True)
    with open(os.path.join(C.DOCS, "data.json"), "w", encoding="utf-8") as fh:
        json.dump(data, fh, separators=(",", ":"))

    # docs/evidence.json: every evidence row per gene, loaded by the gene pages.
    # Notes that only repeat the source are left out to keep the file small.
    terms = {r["term"]: r["name"] for r in C.read_tsv(C.GO_TERMS_TSV)}
    sources = ["ecocyc_go", "ecocyc", "ecocyc_summary", "ecocyc_typed", "literature"]
    out = {}
    for gid, rows in ev_by_gene.items():
        dec = decisive.get(gid, set())
        order = sorted(rows, key=lambda r: (id(r) not in dec, C.CATEGORIES.index(r["category"])
                                            if r["category"] in C.CATEGORIES else 99))
        out[gid] = [[r["category"], r["evidence_code"], r["aspect"], r["term"],
                     terms.get(r["term"], ""), r["reference"],
                     sources.index(r["source"]) if r["source"] in sources else -1, r["date"],
                     "" if r["note"].startswith(("EcoCyc", "cited in the EcoCyc")) and
                     " complex " not in r["note"] and " reaction " not in r["note"] and
                     " regulation " not in r["note"] else r["note"],
                     1 if id(r) in dec else 0] for r in order]
    with open(os.path.join(C.DOCS, "evidence.json"), "w", encoding="utf-8") as fh:
        json.dump({"sources": sources, "genes": out}, fh, separators=(",", ":"))


if __name__ == "__main__":
    main()
