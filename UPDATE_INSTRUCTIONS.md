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

## Rules (version 1, fixed on 2026-12-29)

These rules decide every class and every evidence row. They were settled with the
maintainer after the full recheck of 2026-12-29 and are applied unchanged to all new
literature. **An agent never changes them**: not this section, not `classify` in
`scripts/common.py`, and not a gene's class by hand. Only the maintainer can change a
rule; a change gets a new version number and date here and in `RULES_VERSION` in
`scripts/common.py`, is explained in that week's report, and the over-time series on the
website restarts, because numbers under different rules are not comparable.

### R1. Classes (computed by `summarize.py`, never set by hand)

| Class | Rule |
|---|---|
| Well characterized | a row of category *direct* (IDA, EXP) with aspect `F` and a specific term: a named activity, substrate, ligand, DNA or RNA site, or partner. Generic terms ("protein binding", "binding", "identical protein binding", "dimerization") do not count. |
| Partially characterized | any row of category *direct*, *genetic* (IMP, IGI) or *interaction* (IPI) with aspect `F`, `P` or `-`; or *high-throughput* rows (HTP, HDA, HMP, HGI) from at least 2 different references |
| Uncharacterized | everything else |

Never counted, but always recorded: expression (IEP, HEP), cellular location (aspect
`C`), statements (TAS, NAS, IC), predictions (ISS, IBA, IEA …), and anything from a
preprint (`PPR:` reference) until the peer-reviewed version is curated.

### R2. Coding a paper (parts B and D)

1. **Only this gene's product.** The finding must concern the product of this E. coli
   gene. A protein of the same name in another organism, an unrelated word that looks
   like the symbol (Mali for *malI*, "Tauc plot" for *tauC*), or a gene that is only
   listed is not evidence. Use exact letter case.
2. **Other E. coli strains** (EHEC, UPEC, B, W …) count normally when the gene is the
   same gene. Work done only in **another species** is `ISS`, with the organism named in
   the note.
3. **`IDA` + `F`** only when the paper demonstrates that specific activity or binding
   for this product: purified protein, cell extract, or a cellular assay that isolates
   this product. A structure with no ligand, activity or partner is `IDA` with aspect
   `-` (it makes a gene partial, not well characterized).
4. **Whole-cell conversions** by an overexpressed enzyme (typical of metabolic
   engineering) are `IMP`, not `IDA`.
5. **Operon-level experiments** (the whole operon deleted or overexpressed) are `IMP`
   for each gene, and the note says that the operon, not the single gene, was tested.
6. **Genome-scale screens:** a scored hit is `HMP` (mutant or overexpression screen),
   `HDA` (proteome-scale assay) or `HTP` (other). Appearing in a differential-expression
   table is `IEP` at most.
7. **tRNA and rRNA genes:** work on an isoacceptor class that does not say which gene
   copy was studied is `TAS`, and the note says so.
8. **Negative results** (a mutant without phenotype, no activity found) are `TAS`,
   aspect `-`, with a note starting "negative result:"; they do not count.
9. **Statements and reviews** without data are `TAS`. If no paper has data on the gene,
   say so in the note.
10. **Notes** say what was shown, by which method, on which product, in your own words,
    at most 25 words. They are shown on the website as the AI's reasoning.
11. If the abstract (and the open full text, when there is one) does not show enough to
    decide, record nothing for that paper and mark it `unclear`. Never guess.

### R3. Searching for evidence on one gene (part D2)

PubMed for the gene symbol and "coli" in title or abstract
(`"<symbol>"[tiab] AND coli[tiab]`), papers not already cited by EcoCyc or on record,
newest first, at most 5 read per gene; also the EcoCyc curator summary and the UniProt
entry. Every search is recorded as a `literature` row whose note starts with `search:`,
also when nothing was found (code `ND`, reference `GO_REF:0000015`).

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
| IPI | interaction | shows a physical interaction with another specific molecule |
| IEP | expression | shows regulation of the gene's expression by a condition (recorded, but not evidence of function) |
| HTP, HDA, HMP, HGI | high_throughput | reports genome-scale screens or proteomics that include the gene |
| HEP | expression | reports genome-scale transcriptomics (recorded, but not evidence of function) |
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

Apply the coding rules R2 above. In addition:
- Do not edit or delete rows whose `source` is `ecocyc`, `ecocyc_go` or
  `ecocyc_summary`. They are the EcoCyc baseline.
- Never change a gene's class by hand. `summarize.py` derives every class from all
  the gene's evidence with the rules in `scripts/common.py` (summarized in part D).
  So choose code, aspect and term carefully. `IDA` + aspect `F` with a specific term
  makes a gene well characterized: use it only when a specific activity or binding
  (a substrate, ligand, DNA site or named partner, not just "protein binding") was
  demonstrated for this gene's product with the purified protein, a cell extract, or a
  cellular assay that isolates this gene's product. Whole-cell
  biotransformations with an overexpressed enzyme, especially of non-natural
  substrates in metabolic-engineering papers, are `IMP` (overexpression phenotype),
  not `IDA`.
- Evidence from preprints is recorded but does not change a class until the
  peer-reviewed version is curated.
- Skip evidence that EcoCyc already has, i.e. papers with status `in_ecocyc`.
- If a paper is about a well-characterized gene but shows a clearly new function,
  record it too. It shows up on the gene's web page.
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

## Recheck of classifications
<genes typed, searched and checked this week (part D), the class changes this caused, and how many remain: python scripts/summarize.py --todo-count.>

## Notes
<problems with the scans (see the workflow log), ambiguous gene names to add to AMBIGUOUS in scan_literature.py, suggestions.>
```

Link papers as `https://doi.org/<doi>` or `https://pubmed.ncbi.nlm.nih.gov/<pmid>`.
Then run `python scripts/summarize.py` once more, so the website includes the report.

## Part D: Recheck of classifications (daily while genes are listed, up to 100 genes per run)

Each gene's class is derived from **all** its evidence by the rules R1 above. EcoCyc's class and
the Ghatak et al. 2019 y-ome are kept for comparison. Where our class and EcoCyc's
differ, an agent looks once at why. List the genes with

```
python scripts/summarize.py --todo
```

Each line gives the task (`type`, `find` or `check`), b-number, symbol, EcoCyc class
and product. Work through them in the listed order, at most 100 genes per run. EcoCyc's
own text for a gene is in the local, untracked folder `databases/ecocyc/<version>/data/`
(`genes.dat`, and `proteins.dat` or `rnas.dat` for the product: its `COMMENT` is the
curator summary; `|CITS: [12345]|` gives PubMed ids). Fetch abstracts as in part B2
(NCBI E-utilities is fastest). Every note you write is shown in the gene's panel on the website as
the AI's reasoning, so make it specific: what was shown, by which method, on which
gene product.

### D1. `type`: our class is lower than EcoCyc's; EcoCyc cites papers without evidence codes

These papers are the gene's rows with `source` = `ecocyc_summary`. Read the curator
summary, then the abstracts of the cited papers (at most 5 per gene; choose those the
summary relies on for the gene's function). For each paper that shows something about
**this gene's product**, add a row with `source` = `ecocyc_typed`, code, aspect and term
as in part B2, `reference` = `PMID:<pmid>` and a note in your own words. Work in another
species counts only as `ISS`, with the organism named in the note (rule R2.2). Expression
changes are `IEP` (recorded, but not evidence of function). If none of the papers has
data on the gene itself, add one `ecocyc_typed` row with code `TAS` and the note
"summary papers reviewed; no experimental data for this gene".

### D2. `find`: our class is still lower than EcoCyc's and nothing explains it

Search once: the EcoCyc curator summary and its papers, the UniProt entry
(`https://rest.uniprot.org/uniprotkb/search?query=gene:<symbol>+AND+organism_id:83333&format=tsv&fields=accession,protein_name,cc_function,lit_pubmed_id`),
and PubMed as in rule R3. Record the result in `data/evidence.tsv`
with `source` = `literature` and a note that **starts with `search:`**:
- experimental evidence: codes as in part B2;
- sequence-based support only (e.g. an IS transposase identical to a characterized one):
  `ISS`/`ISA`, reference = PMID or `UniProt:<accession>` of the characterized homolog;
- nothing: code `ND`, aspect `-`, term `-`, reference `GO_REF:0000015`, note
  "search: EcoCyc, UniProt, PubMed on <date>; no evidence".

### D3. `check`: our class is higher than EcoCyc's, decided by evidence an agent curated

Re-read the paper behind each decisive row (highlighted in the gene's panel on the website; the rows of
the gene with `source` `literature` or `ecocyc_typed` that meet the deciding rule). Ask:
does it really show this, for this gene's product, by this kind of experiment? Is a
generic term hiding behind a specific-looking note? Is it a metabolic-engineering
conversion that should be `IMP`? Then either keep the row and append
` [checked <date>]` to its note, or correct code, aspect or term (and append
` [corrected <date>: <what changed>]` plus ` [checked <date>]`), or remove the row if the
paper does not support it.

Run `python scripts/summarize.py` at the end, as in B3. The weekly report (part C)
gives the number of genes rechecked and the class changes this caused.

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
