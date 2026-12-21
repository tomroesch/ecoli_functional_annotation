# Update instructions

This file says how the database is kept up to date. The scans (part A) run in GitHub
Actions (`.github/workflows/`). The review (part B) and the weekly report (part C)
are carried out by Claude Code on the maintainer's computer: `scripts/local_review.sh`
runs daily, pulls the repository, starts Claude on this file and pushes the commit. A person can
follow the same steps by hand.

The goal: (1) find papers and preprints that bear on the function of E. coli K-12
genes, prioritising the y-ome (genes EcoCyc classes as *uncharacterized* or
*partially characterized*), (2) record the evidence they contain in a form that is
comparable between genes, and (3) report what changed each week.

All scripts use only the Python 3 standard library. Run them from the repository root.

---

## Part A: Scans (GitHub Actions; no need to run them during a review)

| When | Command | What it finds |
|---|---|---|
| Daily | `python scripts/scan_literature.py abstracts` | Papers newly indexed by Europe PMC that name a K-12 gene in title or abstract (index date, so late-indexed papers are not missed). |
| Weekly | `python scripts/scan_literature.py fulltext` | Full-text search for uncharacterized genes in papers **published in the last 7 days** whose title or abstract mentions *coli*. Europe PMC ignores letter case, so each hit is confirmed against the paper's own text with exact case (e.g. *yeaR* but not "year") before it is added. |
| After each | `python scripts/summarize.py` | Recomputes classes, history and website data. |

Each scan adds papers to `data/literature.tsv` with status `new` when they name a
y-ome gene. `python scripts/summarize.py --backlog` prints how many wait for review.
`scripts/local_review.sh` runs part B whenever more than 20 papers wait, part D
whenever `summarize.py --todo` lists genes, and parts B, D and C every Monday (after
the weekly scan). It pulls before and commits and pushes
after, so the agent only edits files.

**Before starting** a review: `git pull`. **After finishing**: run
`python scripts/summarize.py`, commit `data/`, `docs/` and `reports/` with the message
`Daily review <date>: <n> papers` or `Weekly update <date>: <n> papers reviewed,
<m> genes upgraded`, then `git pull --rebase` and `git push`. If the rebase reports a
conflict in a generated file (`data/genes.tsv`, `data/history.tsv`, `docs/data.json`),
keep either side and run `summarize.py` again before continuing the rebase.

## Part B: Review procedure (daily while the backlog is large, and weekly)

### B1. Pick the papers to review

Review rows of `data/literature.tsv` whose `status` is `new`, in this order:

1. `priority` = `uncharacterized`, then `partial`.
2. Within each priority, papers that match **few** genes (1 to 3) come first. They are
   usually about those genes. Papers matching many genes are usually screens: review
   them once and treat them as possible high-throughput evidence.
3. Newest `pub_date` first.

Review at most **150 papers** per run. Leave the rest as `new`; the next run continues.

### B2. Review each paper

Get the abstract, and the full text when it is open access, from Europe PMC:

- Record and abstract: `https://www.ebi.ac.uk/europepmc/webservices/rest/search?query=EXT_ID:<pmid>%20AND%20SRC:MED&resultType=core&format=json`
  (for a preprint, use the `PPR` id: `query=EXT_ID:<id>%20AND%20SRC:PPR`)
- Open-access full text: `https://www.ebi.ac.uk/europepmc/webservices/rest/<PMCID>/fullTextXML`
- If Europe PMC is slow or failing, use NCBI E-utilities for PubMed records instead:
  `https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pubmed&id=<pmid1>,<pmid2>&rettype=abstract&retmode=xml`
  (up to 200 ids per call) and `...efetch.fcgi?db=pmc&id=<PMCID>` for open-access full text.
  Keep Europe PMC for preprints.

For every matched y-ome gene, answer three questions:

1. **Is it really this gene?** It must be the E. coli gene (K-12 or a close strain
   with the same gene). It must not be a protein with the same name in another
   organism (e.g. *Pseudomonas* YfiR, *Bacillus* y-genes), a plasmid tool, or a
   strain name.
2. **Is the gene studied, or only listed?** A gene that appears only in a table of
   differentially expressed genes is high-throughput evidence at most.
3. **What kind of evidence is new?** Use the GO evidence codes below. Each maps to
   one category (defined in `scripts/common.py`):

| Code | Category | Use when the paper… |
|---|---|---|
| IDA | direct | assays the purified or expressed product (activity, binding, structure with ligand, localisation by direct assay) |
| EXP | direct | reports direct experimental evidence that fits no more specific code |
| IMP | genetic | shows a phenotype of a mutant, deletion or point mutation of this gene |
| IGI | genetic | shows a genetic interaction or complementation |
| IPI | interaction_expression | shows a physical interaction with another specific molecule |
| IEP | interaction_expression | shows specific regulation of the gene's expression by a condition |
| HTP, HDA, HMP, HGI, HEP | high_throughput | reports genome-scale screens, proteomics or transcriptomics that include the gene |
| ISS, ISO, IBA | computational | reports only predictions (structure models, homology, machine learning) |
| TAS | author_statement | states a function without showing the data |

Then update the files.

**`data/literature.tsv`**: set for the paper:
- `status`: `relevant` (you added evidence), `not_relevant` (no new functional
  evidence for any matched y-ome gene) or `unclear` (a person should decide; say why in
  the summary).
- `reviewed`: today's date (YYYY-MM-DD).
- `summary`: one sentence in your own words, at most 30 words, that names the gene and
  the evidence, e.g. "YciX: purified protein binds Zn2+ (IDA); deletion mutant
  sensitive to EDTA (IMP)." Never copy sentences from the paper.

**`data/evidence.tsv`**: for each `relevant` paper, add one row per gene and finding:

| Column | Value |
|---|---|
| gene_id | the b-number from `matched_genes` |
| source | `literature` (always) |
| evidence_code | a code from the table above |
| category | leave empty: `summarize.py` fills it in |
| aspect | `F` molecular function, `P` biological process, `C` cellular component |
| term | a GO term id (`GO:0008270`) if one fits clearly, otherwise a few words |
| reference | `PMID:<pmid>`; for preprints `PPR:<id>` |
| date | publication year |
| note | what was shown, in your own words, at most 25 words |

Rules:
- Do not edit or delete rows whose `source` is `ecocyc` or `ecocyc_go`. They are the
  EcoCyc baseline.
- Never change a gene's class by hand. `summarize.py` derives the class from the
  evidence using the rules in `scripts/common.py`:
  - new experimental evidence for function or process upgrades *uncharacterized* to *partial*;
  - new `direct` evidence for a molecular function (aspect `F`) upgrades to *well characterized*.
  So choose the aspect and code carefully. Use `F` + `IDA` only when an activity or
  binding was demonstrated for this gene's product with the purified protein, a cell
  extract, or a cellular assay that isolates this gene's product. Whole-cell
  biotransformations with an overexpressed enzyme, especially of non-natural
  substrates in metabolic-engineering papers, are `IMP` (overexpression phenotype),
  not `IDA`.
- Evidence from preprints is recorded but does not change a class until the
  peer-reviewed version is curated.
- Skip evidence that EcoCyc already has, i.e. papers with status `in_ecocyc`.
- If a paper is about a well-characterized gene but shows a clearly new function,
  record it too. It does not change the class, but it shows up on the website.
- Base every decision on what you have read (abstract, and full text when open
  access). If neither shows enough to decide, use `unclear`. Never guess.

### B3. Recompute and check

```
python scripts/summarize.py
```

This validates every curated row (known gene, code matches category, aspect, required
fields) and stops with a list of problems if anything is wrong. Fix the rows and run it
again until it succeeds.

## Part C: Weekly report (weekly run only)

Create `reports/<today>.md` (e.g. `reports/2026-12-21.md`); if that file already
exists, add this week's report as a new section at its end instead of creating a second file. The report covers the
last 7 days, including the daily backlog reviews: use the rows of `data/history.tsv`
from today and from 7 days ago, the rows of `data/literature.tsv` whose `reviewed`
date falls in the last 7 days, and the `data/evidence.tsv` rows that cite those papers.
`python scripts/summarize.py --week` prints the week's totals (papers reviewed, genes
that changed class) over all runs; the summary must use these, not only today's run.

```
# Weekly update <date>

## Summary
<2–4 sentences: papers found and reviewed this week, genes upgraded, current y-ome size, backlog.>

| | Last week | Now | Change |
|---|---|---|---|
| Uncharacterized | | | |
| Partially characterized | | | |
| Well characterized | | | |
| Papers reviewed (total) | | | |

## Genes upgraded
<one line per gene: gene, b-number, old → new class, evidence code, paper link. "None" if none.>

## New evidence for y-ome genes that did not change a class
<one line per gene and finding, with the paper link.>

## Papers needing a human decision
<papers marked unclear, with the reason.>

## Backlog
<number of papers still marked new, by priority.>

## Evidence completion
<genes found, typed or marked ND this week (part D), and how many remain: python scripts/summarize.py --todo-count.>

## Notes
<problems with the scans (see the workflow log), ambiguous gene names to add to AMBIGUOUS in scan_literature.py, suggestions.>
```

Link papers as `https://doi.org/<doi>` or `https://pubmed.ncbi.nlm.nih.gov/<pmid>`.
Then run `python scripts/summarize.py` once more, so the website includes the report.

## Part D: Evidence completion (daily while genes are listed, up to 50 genes per run)

Every gene that is not uncharacterized must have evidence on record, and that evidence
should carry an evidence code so genes can be compared. List the genes that still need
work with

```
python scripts/summarize.py --todo
```

Each line gives the task (`find` or `type`), b-number, symbol, EcoCyc class and
product. Do all `find` genes first, then `type` genes, at most 50 genes in total per
run. EcoCyc's own text for a gene is in the local, untracked folder
`databases/ecocyc/<version>/data/` (`genes.dat`, and `proteins.dat` or `rnas.dat` for
the product: its `COMMENT` is the curator summary; `|CITS: [12345]|` gives PubMed ids).
Fetch abstracts as in part B2 (NCBI E-utilities is fastest).

### D1. `find`: EcoCyc classes the gene above uncharacterized, but nothing is on record

Look for evidence once, in this order: the EcoCyc curator summary and the papers it
cites; the gene's UniProt entry (`https://rest.uniprot.org/uniprotkb/search?query=gene:<symbol>+AND+organism_id:83333&format=tsv&fields=accession,protein_name,cc_function,lit_pubmed_id`);
a PubMed search for the symbol together with "coli". Then add rows to
`data/evidence.tsv` with `source` = `literature`:

- Experimental evidence found: use the codes and rules of part B2 (this can upgrade a class).
- Only sequence-based support, e.g. an insertion-element transposase copy identical to a
  characterized one, or a domain with a known activity: code `ISS` (or `ISA`), aspect
  `F` or `P`, `reference` = the PMID or `UniProt:<accession>` of the characterized
  homolog, `note` naming the homolog and the identity.
- Nothing at all: one row with code `ND`, aspect `-`, term `-`, `reference` =
  `GO_REF:0000015`, `note` = "searched EcoCyc, UniProt, PubMed on <date>; no evidence".
  The gene then counts as uncharacterized (rule in `scripts/common.py`).

### D2. `type`: supported only by papers cited in EcoCyc's curator summary

These papers (rows with `source` = `ecocyc_summary` for the gene) have no evidence code.
Read the curator summary, then the abstracts of the cited papers (at most 5 per gene;
choose those the summary relies on for the gene's function). For each paper that shows
something about **this gene's product**, add a row with `source` = `ecocyc_typed`, the
code, aspect and term as in part B2, `reference` = `PMID:<pmid>` and a short note in
your own words. Work in other strains or species counts only with an `ISS` code and the
organism named in the note. If none of the papers has data on the gene itself, add one
`ecocyc_typed` row with code `TAS` and the note "summary papers reviewed; no
experimental data for this gene". Typed rows never change a gene's class: EcoCyc's
curators have already weighed these papers.

Run `python scripts/summarize.py` at the end, as in B3.

---

## When EcoCyc publishes a new release (manual, a few times a year)

EcoCyc flat files need a BioCyc licence and login, so this is the one step that is
not automated. It is done on a local copy of the repository.
1. Download the release into `databases/ecocyc/<version>/`. The `databases/` folder
   exists only locally; `.gitignore` keeps it out of the repository.
2. `python scripts/import_ecocyc.py databases/ecocyc/<version>/data`.
   This replaces the EcoCyc baseline and keeps all `literature` evidence rows.
3. `python scripts/summarize.py`, and write a report that compares the new baseline
   with the previous one.
