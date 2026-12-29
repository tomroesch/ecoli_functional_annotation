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
GO_TERMS_TSV = os.path.join(DATA, "go_terms.tsv")
GHATAK_TSV = os.path.join(DATA, "ghatak2019_yome.tsv")

TODAY = dt.date.today().isoformat()

# ---------------------------------------------------------------------------
# Column definitions (the order is the order written to disk)
# ---------------------------------------------------------------------------
GENE_COLS = [
    "gene_id", "symbol", "synonyms", "ecocyc_id", "gene_type", "product",
    "class", "ecocyc_class", "ghatak_2019", "class_reason", "best_function_evidence",
    "n_direct", "n_genetic", "n_interaction", "n_high_throughput",
    "n_author_statement", "n_computational", "n_expression", "n_ecocyc_pubs",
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
    "papers_tracked", "papers_reviewed", "differs_from_ecocyc", "backlog",
]

# ---------------------------------------------------------------------------
# Evidence categories, strongest first. Every evidence code from GO (GAF) or
# from EcoCyc's own EV-* ontology is mapped onto one of these, which is what
# makes evidence comparable between genes.
# ---------------------------------------------------------------------------
CATEGORIES = [
    "direct",            # biochemical/biophysical assay of the product (IDA, EXP)
    "genetic",           # mutant/overexpression phenotype, complementation (IMP, IGI)
    "interaction",       # physical interaction with a specific partner (IPI)
    "high_throughput",   # genome-scale screens and proteomics (HTP, HDA, HMP, HGI)
    "author_statement",  # author or curator statement without data (TAS, NAS, IC)
    "computational",     # sequence similarity, phylogeny, automated (ISS, IBA, IEA ...)
    "expression",        # expression pattern (IEP, HEP): recorded, but NOT evidence of function
]
FUNCTION_CATEGORIES = CATEGORIES[:-1]        # everything except expression
LOW_THROUGHPUT = {"direct", "genetic", "interaction"}
EXPERIMENTAL = LOW_THROUGHPUT | {"high_throughput"}

GO_CODE_CATEGORY = {
    "EXP": "direct", "IDA": "direct",
    "IMP": "genetic", "IGI": "genetic",
    "IPI": "interaction",
    "IEP": "expression", "HEP": "expression",
    "HTP": "high_throughput", "HDA": "high_throughput", "HMP": "high_throughput",
    "HGI": "high_throughput",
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
        if code.startswith("EV-EXP-IPI"):
            return "interaction"
        if code.startswith("EV-EXP-IEP") or code.startswith("EV-HTP-HEP"):
            return "expression"
        if code.startswith("EV-HTP"):
            return "high_throughput"
        if code.startswith("EV-COMP"):
            return "computational"
        if code.startswith("EV-AS") or code.startswith("EV-IC") or code.startswith("EV-EXP-TAS"):
            return "author_statement"
    return ""


# ---------------------------------------------------------------------------
# Gene classes. 'class' is this project's call, derived from ALL evidence rows of a
# gene (EcoCyc's and ours) by the rules in classify(). 'ecocyc_class' (EcoCyc's
# CHARACTERIZATION, scheme of Moore et al. 2024) and 'ghatak_2019' (y-ome list of
# Ghatak et al. 2019) are kept next to it for comparison, never overwritten.
# ---------------------------------------------------------------------------
CLASSES = ["well_characterized", "partial", "uncharacterized"]
YOME = {"partial", "uncharacterized"}
CURATED = ("literature", "ecocyc_typed")  # sources written by this project's reviews

# GO terms too unspecific to say what a gene product does.
GENERIC_TERMS = {
    "GO:0005515",  # protein binding
    "GO:0005488",  # binding
    "GO:0042802",  # identical protein binding
    "GO:0042803",  # protein homodimerization activity
    "GO:0046983",  # protein dimerization activity
    "GO:0003674",  # molecular_function (root)
}
GENERIC_WORDS = {"protein binding", "binding", "identical protein binding",
                 "protein homodimerization activity", "protein dimerization activity"}


def is_generic(term):
    t = term.strip()
    return t in GENERIC_TERMS or t.lower() in GENERIC_WORDS


def counts_for_function(r):
    """Rows that can support a class: a function category, aspect F (function),
    P (process) or - (unspecified), and not from a preprint."""
    return r["category"] in FUNCTION_CATEGORIES and r["aspect"] in ("F", "P", "-") \
        and not r["reference"].startswith("PPR:")


# Classification rules: version 1, fixed on 2026-12-29 (UPDATE_INSTRUCTIONS.md, section Rules).
# Agents must not change classify() or the rules it uses; see that section.
RULES_VERSION = "1"
RULES_DATE = "2026-12-29"


def classify(rows):
    """Return (class, reason, decisive rows) for one gene's evidence rows.

      well_characterized  direct evidence for a specific molecular function:
                          category 'direct', aspect F, and not a generic term
                          such as 'protein binding'.
      partial             any low-throughput experimental evidence for function or
                          process (direct, genetic or physical interaction), or
                          high-throughput evidence from at least 2 independent studies.
      uncharacterized     everything else: a single screen, expression patterns,
                          predictions, statements without data, or nothing.

    Cellular location (aspect C), expression patterns and preprints never count.
    """
    use = [r for r in rows if counts_for_function(r)]
    well = [r for r in use if r["category"] == "direct" and r["aspect"] == "F" and not is_generic(r["term"])]
    if well:
        return ("well_characterized",
                "direct evidence for a specific molecular function", well)
    low = [r for r in use if r["category"] in LOW_THROUGHPUT]
    htp = [r for r in use if r["category"] == "high_throughput"]
    htp_refs = {r["reference"] for r in htp}
    if low:
        cats = sorted({r["category"] for r in low}, key=CATEGORIES.index)
        return ("partial", "experimental evidence for function or process (" + ", ".join(cats) +
                "), but no direct evidence for a specific molecular function", low)
    if len(htp_refs) >= 2:
        return ("partial", f"high-throughput evidence from {len(htp_refs)} independent studies, "
                "but no low-throughput experiment", htp)
    present = []
    if htp:
        present.append("high-throughput evidence from only 1 study (2 needed)")
    others = sorted({r["category"] for r in use} - EXPERIMENTAL, key=CATEGORIES.index)
    present += [c.replace("_", " ") for c in others]
    if any(r["category"] == "expression" for r in rows):
        present.append("expression patterns (not evidence of function)")
    if any(r["category"] in EXPERIMENTAL and r["aspect"] == "C" for r in rows):
        present.append("experimental cellular location (not evidence of function)")
    if any(r["reference"].startswith("PPR:") and r["category"] in EXPERIMENTAL for r in rows):
        present.append("preprint evidence (counts once peer reviewed)")
    reason = "no experimental evidence for function"
    if present:
        reason += "; on record: " + "; ".join(present)
    return ("uncharacterized", reason, htp)


def best_category(rows):
    """Strongest function category among rows that can support a class."""
    present = {r["category"] for r in rows if counts_for_function(r)}
    for c in FUNCTION_CATEGORIES:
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
        if not category_for(e["evidence_code"]) and e["evidence_code"] != "ND":
            problems.append(f"{where}: unknown evidence code '{e['evidence_code']}'")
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


RANK = {"uncharacterized": 0, "partial": 1, "well_characterized": 2}


def is_search_record(r):
    return r["source"] == "literature" and r["note"].lower().startswith("search:")


def evidence_todo(genes, evidence):
    """Genes whose classification still needs an agent's attention
    (UPDATE_INSTRUCTIONS.md part D). Compares our class with EcoCyc's:
      'type'   ours is lower and EcoCyc's curator summary cites papers that nobody
               has typed yet (rows with source 'ecocyc_summary', no 'ecocyc_typed').
      'find'   ours is still lower and no search has been recorded yet
               (a 'literature' row whose note starts with 'search:').
      'check'  ours is higher, decided by evidence an agent curated: those rows are
               re-checked once (their note gets '[checked <date>]').
    Returned in that order."""
    rows = {}
    for e in evidence:
        rows.setdefault(e["gene_id"], []).append(e)
    todo = []
    for g in genes:
        if g["ecocyc_class"] not in RANK:
            continue
        r = rows.get(g["gene_id"], [])
        cls, _, decisive = classify(r)
        if RANK[cls] < RANK[g["ecocyc_class"]]:
            if any(x["source"] == "ecocyc_summary" for x in r) and \
                    not any(x["source"] == "ecocyc_typed" for x in r):
                todo.append((g, "type"))
            elif not any(is_search_record(x) for x in r):
                todo.append((g, "find"))
        elif RANK[cls] > RANK[g["ecocyc_class"]]:
            if any(x["source"] in CURATED and "[checked" not in x["note"] for x in decisive):
                todo.append((g, "check"))
    order = {"type": 0, "find": 1, "check": 2}
    return sorted(todo, key=lambda t: order[t[1]])
