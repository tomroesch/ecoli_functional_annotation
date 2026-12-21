"""Recompute per-gene summaries, record the day's counts and write the website data.

Usage:  python scripts/summarize.py             (recompute everything)
        python scripts/summarize.py --backlog   (only print how many papers wait for review)
        python scripts/summarize.py --week      (only print what the last 7 days changed)
        python scripts/summarize.py --todo      (only list genes whose evidence needs work;
                                                 --todo-count prints just the number)

Run after any change to data/evidence.tsv or data/literature.tsv (by a script or
by hand). It
  1. fills the summary columns of data/genes.tsv (evidence counts per category,
     best evidence for function, current class via the rules in common.py),
  2. adds or replaces today's row in data/history.tsv,
  3. writes docs/data.json, which the website (docs/index.html) displays.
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
    for e in evidence:  # fill category for curated rows if left empty
        if e["source"] in C.CURATED and not e["category"]:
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

    upgraded = 0
    for g in genes:
        rows = ev_by_gene[g["gene_id"]]
        counts = collections.Counter(r["category"] for r in rows)
        for c in C.CATEGORIES:
            g["n_" + c] = counts.get(c, 0)
        new = [r for r in rows if r["source"] == "literature"]
        g["n_new_evidence"] = len(new)
        g["n_new_papers"] = open_papers.get(g["gene_id"], 0)
        g["best_function_evidence"] = C.best_category(rows)
        g["class"] = C.current_class(g["ecocyc_class"], rows)
        if g["class"] != g["ecocyc_class"]:
            g["class_changed"] = g.get("class_changed") or C.TODAY
            upgraded += 1
        else:
            g["class_changed"] = ""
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
        "genes_upgraded": upgraded,
        "backlog": backlog(),
    }
    history = [h for h in C.read_tsv(C.HISTORY_TSV) if h["date"] != C.TODAY] + [today]
    history.sort(key=lambda h: h["date"])
    C.write_tsv(C.HISTORY_TSV, history, C.HISTORY_COLS)

    write_site_data(genes, evidence, literature, history, state)
    print(f"{total} classified genes: {n['well_characterized']} well, {n['partial']} partial, "
          f"{n['uncharacterized']} uncharacterized ({today['uncharacterized_pct']}%); "
          f"{upgraded} upgraded since EcoCyc {state.get('ecocyc_version', '')}")


def write_site_data(genes, evidence, literature, history, state):
    gene_cols = ["gene_id", "symbol", "product", "gene_type", "ecocyc_id", "ecocyc_class", "class",
                 "best_function_evidence"] + ["n_" + c for c in C.CATEGORIES] + \
                ["n_ecocyc_pubs", "n_new_papers", "n_new_evidence", "class_changed"]
    profile = {cls: collections.Counter() for cls in C.CLASSES}
    for g in genes:
        if g["class"] in profile:
            profile[g["class"]][g["best_function_evidence"]] += 1
    papers = [p for p in literature if p["status"] != "mention"]
    reports = []
    for path in sorted(glob.glob(os.path.join(C.REPORTS, "20*.md")), reverse=True):
        with open(path, encoding="utf-8") as fh:
            reports.append({"name": os.path.basename(path), "markdown": fh.read()})
    data = {
        "generated": C.TODAY,
        "ecocyc_version": state.get("ecocyc_version", ""),
        "last_scans": {k: v for k, v in state.items() if k.startswith("last_")},
        "categories": C.CATEGORIES,
        "classes": C.CLASSES,
        "history": history,
        "evidence_profile": {k: dict(v) for k, v in profile.items()},
        "gene_cols": gene_cols,
        "genes": [[g[c] for c in gene_cols] for g in genes],
        "papers": [{k: p[k] for k in C.LITERATURE_COLS if k not in ("first_seen",)} | {"first_seen": p["first_seen"]}
                   for p in papers],
        "new_evidence": [e for e in evidence if e["source"] in C.CURATED],
        "reports": reports,
    }
    os.makedirs(C.DOCS, exist_ok=True)
    with open(os.path.join(C.DOCS, "data.json"), "w", encoding="utf-8") as fh:
        json.dump(data, fh, separators=(",", ":"))


if __name__ == "__main__":
    main()
