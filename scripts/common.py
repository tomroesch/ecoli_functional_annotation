"""Shared definitions for all scripts: file locations, TSV input/output,
the evidence-category scheme and the rules that assign each gene its class.

Everything that decides how genes are compared lives in this one file, so the
rules can be read (and changed) in one place.
"""
import csv
import json
import datetime as dt
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
DOCS = os.path.join(ROOT, "docs")
REPORTS = os.path.join(ROOT, "reports")

GENES_TSV = os.path.join(DATA, "genes.tsv")
EVIDENCE_TSV = os.path.join(DATA, "evidence.tsv")
LITERATURE_TSV = os.path.join(DATA, "literature.tsv")
HISTORY_TSV = os.path.join(DATA, "history.tsv")
STATE_JSON = os.path.join(DATA, "state.json")
ECOCYC_REFS_TSV = os.path.join(DATA, "ecocyc_references.tsv")

TODAY = dt.date.today().isoformat()

# ---------------------------------------------------------------------------
# Column definitions (the order is the order written to disk)
# ---------------------------------------------------------------------------
GENE_COLS = [
    "gene_id", "symbol", "synonyms", "ecocyc_id", "gene_type", "product",
    "ecocyc_class", "class", "best_function_evidence",
    "n_direct", "n_genetic", "n_interaction_expression", "n_high_throughput",
    "n_author_statement", "n_computational", "n_ecocyc_pubs",
    "n_new_papers", "n_new_evidence", "class_changed",
]
EVIDENCE_COLS = [
    "gene_id", "source", "evidence_code", "category", "aspect", "term",
    "reference", "date", "note",
]
LITERATURE_COLS = [
    "paper_id", "pmid", "doi", "title", "journal", "pub_date", "first_seen",
    "matched_genes", "matched_symbols", "matched_in", "priority",
    "status", "reviewed", "summary",
]
HISTORY_COLS = [
    "date", "ecocyc_version", "classified_genes", "well_characterized",
    "partial", "uncharacterized", "yome_pct", "uncharacterized_pct",
    "papers_tracked", "papers_reviewed", "genes_upgraded", "backlog",
]

# ---------------------------------------------------------------------------
# Evidence categories, strongest first. Every evidence code from GO (GAF) or
# from EcoCyc's own EV-* ontology is mapped onto one of these, which is what
# makes evidence comparable between genes.
# ---------------------------------------------------------------------------
CATEGORIES = [
    "direct",                  # biochemical/biophysical assay of the product
    "genetic",                 # mutant phenotype, genetic interaction, complementation
    "interaction_expression",  # physical interaction or expression pattern
    "high_throughput",         # genome-scale screens (HTP, HDA, HMP, HGI, HEP)
    "author_statement",        # traceable/non-traceable author or curator statement
    "computational",           # sequence similarity, phylogeny, automated (IEA)
]
EXPERIMENTAL = {"direct", "genetic", "interaction_expression", "high_throughput"}

GO_CODE_CATEGORY = {
    "EXP": "direct", "IDA": "direct",
    "IMP": "genetic", "IGI": "genetic",
    "IPI": "interaction_expression", "IEP": "interaction_expression",
    "HTP": "high_throughput", "HDA": "high_throughput", "HMP": "high_throughput",
    "HGI": "high_throughput", "HEP": "high_throughput",
    "TAS": "author_statement", "NAS": "author_statement", "IC": "author_statement",
    "ISS": "computational", "ISO": "computational", "ISA": "computational",
    "ISM": "computational", "IGC": "computational", "IBA": "computational",
    "IBD": "computational", "IKR": "computational", "IRD": "computational",
    "RCA": "computational", "IEA": "computational",
}


def category_for(code):
    """Map a GO evidence code (IDA) or EcoCyc evidence code (EV-EXP-IDA-...)
    to one of CATEGORIES. Returns '' for codes that carry no evidence (ND, NR)."""
    code = code.strip().upper()
    if code in GO_CODE_CATEGORY:
        return GO_CODE_CATEGORY[code]
    if code.startswith("EV-"):
        if code.startswith("EV-EXP-IDA") or code == "EV-EXP":
            return "direct"
        if code.startswith("EV-EXP-IMP") or code.startswith("EV-EXP-IGI"):
            return "genetic"
        if code.startswith("EV-EXP-IPI") or code.startswith("EV-EXP-IEP"):
            return "interaction_expression"
        if code.startswith("EV-HTP"):
            return "high_throughput"
        if code.startswith("EV-COMP"):
            return "computational"
        if code.startswith("EV-AS") or code.startswith("EV-IC") or code.startswith("EV-EXP-TAS"):
            return "author_statement"
    return ""


# ---------------------------------------------------------------------------
# Gene classes. 'ecocyc_class' is EcoCyc's curated CHARACTERIZATION value at
# the imported release. 'class' is our current call: EcoCyc's class, upgraded
# by evidence curated from newer literature (source == 'literature').
# ---------------------------------------------------------------------------
CLASSES = ["well_characterized", "partial", "uncharacterized"]
YOME = {"partial", "uncharacterized"}


CURATED = ("literature", "ecocyc_typed")  # sources written by this project's reviews


def current_class(ecocyc_class, rows):
    """Class of a gene from EcoCyc's class and all its evidence rows.

    Upgrade rules applied to evidence rows curated from new literature
    (source 'literature'):
      * uncharacterized -> partial   if any new experimental evidence
                                      (direct/genetic/interaction_expression/
                                      high_throughput) for function (F), process (P)
                                      or unspecified aspect (-).
      * any y-ome class -> well_characterized
                                      if new 'direct' evidence for a molecular
                                      function (aspect F).
    Evidence from preprints (reference starting with 'PPR:') is recorded and shown
    but does not change a class until the peer-reviewed version is curated.
    Evidence typed from papers EcoCyc already cites (source 'ecocyc_typed') is used
    to compare genes but never changes a class.

    Downgrade rule: a gene EcoCyc classes above uncharacterized for which a review
    found no evidence anywhere (a 'literature' row with GO code ND) and which has no
    evidence for function or process becomes uncharacterized."""
    cls = ecocyc_class
    if cls in ("partial", "well_characterized") and best_category(rows) == "none" and \
            any(r["source"] == "literature" and r["evidence_code"] == "ND" for r in rows):
        return "uncharacterized"
    if cls not in YOME:
        return cls
    new_evidence = [e for e in rows if e["source"] == "literature" and not e["reference"].startswith("PPR:")]
    for ev in new_evidence:
        if ev["category"] == "direct" and ev["aspect"] == "F":
            return "well_characterized"
    for ev in new_evidence:
        if ev["category"] in EXPERIMENTAL and ev["aspect"] in ("F", "P", "-"):
            cls = "partial"
    return cls


def best_category(rows):
    """Strongest category among rows that speak to function or process
    (cellular-component-only evidence does not tell us what a gene does)."""
    present = {r["category"] for r in rows if r["aspect"] in ("F", "P", "-") and r["category"]}
    for c in CATEGORIES:
        if c in present:
            return c
    return "none"


PAPER_STATUSES = {
    "new": "found by the scan, not yet reviewed",
    "mention": "names only well-characterized genes; counted, not reviewed",
    "in_ecocyc": "EcoCyc already cites this paper for the matched y-ome genes",
    "relevant": "reviewed; new functional evidence was added to evidence.tsv",
    "not_relevant": "reviewed; no new functional evidence for the matched genes",
    "unclear": "reviewed; needs a human decision (reason in summary)",
}


def validate(genes, evidence, literature):
    """Return a list of problems in hand- or agent-curated rows."""
    ids = {g["gene_id"] for g in genes}
    problems = []
    for i, e in enumerate(evidence, 2):
        if e["source"] not in CURATED:
            continue
        where = f"evidence.tsv line {i}"
        if e["gene_id"] not in ids:
            problems.append(f"{where}: unknown gene_id {e['gene_id']}")
        if category_for(e["evidence_code"]) != e["category"]:
            problems.append(f"{where}: category '{e['category']}' does not match code '{e['evidence_code']}'"
                            f" (expected '{category_for(e['evidence_code'])}')")
        if e["aspect"] not in ("F", "P", "C", "-"):
            problems.append(f"{where}: aspect must be F, P, C or -")
        if e["source"] == "ecocyc_typed" and e["evidence_code"] == "ND":
            problems.append(f"{where}: ND belongs in a 'literature' row")
        if not e["reference"] or not e["note"]:
            problems.append(f"{where}: reference and note are required")
    for i, p in enumerate(literature, 2):
        if p["status"] not in PAPER_STATUSES:
            problems.append(f"literature.tsv line {i}: unknown status '{p['status']}'")
        if p["status"] in ("relevant", "not_relevant", "unclear") and not (p["reviewed"] and p["summary"]):
            problems.append(f"literature.tsv line {i}: reviewed papers need 'reviewed' date and 'summary'")
    return problems


# ---------------------------------------------------------------------------
# TSV helpers
# ---------------------------------------------------------------------------
def read_tsv(path):
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh, delimiter="\t"))


def write_tsv(path, rows, cols):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, delimiter="\t",
                           extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({c: clean(r.get(c, "")) for c in cols})


def clean(v):
    return str(v if v is not None else "").replace("\t", " ").replace("\n", " ").replace("\r", " ")


def read_state():
    """data/state.json: EcoCyc version in use and the date each scan last ran."""
    if not os.path.exists(STATE_JSON):
        return {}
    with open(STATE_JSON, encoding="utf-8") as fh:
        return json.load(fh)


def write_state(state):
    with open(STATE_JSON, "w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=2, sort_keys=True)
        fh.write("\n")


def evidence_todo(genes, evidence):
    """Genes whose evidence still needs work (UPDATE_INSTRUCTIONS.md part D):
      'find'  EcoCyc classes the gene above uncharacterized but no evidence for
              function or process is on record, and no search has been recorded (ND).
      'type'  the only support above computational is papers cited in EcoCyc's
              curator summary (source 'ecocyc_summary', no evidence code), and they
              have not been typed yet (no 'ecocyc_typed' row)."""
    rows = {}
    for e in evidence:
        rows.setdefault(e["gene_id"], []).append(e)
    todo = []
    for g in genes:
        if g["ecocyc_class"] not in ("partial", "well_characterized"):
            continue
        r = rows.get(g["gene_id"], [])
        coded = [x for x in r if x["source"] != "ecocyc_summary"]
        if best_category(r) == "none":
            if not any(x["source"] == "literature" and x["evidence_code"] == "ND" for x in r):
                todo.append((g, "find"))
        elif best_category(coded) in ("none", "computational", "author_statement") and \
                any(x["source"] == "ecocyc_summary" for x in r) and \
                not any(x["source"] == "ecocyc_typed" for x in r):
            todo.append((g, "type"))
    return sorted(todo, key=lambda t: t[1] != "find")  # "find" genes first
