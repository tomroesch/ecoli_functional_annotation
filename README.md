# E. coli K-12 y-ome tracker

> **This repository is entirely AI-generated and maintained.** The code, the
> database, the website and the weekly reports were written by an AI agent
> (Claude, by Anthropic), and an agent keeps them up to date without human review.
> Treat every call as a pointer to the cited paper, not as curated fact.

How well is each gene of *Escherichia coli* K-12 MG1655 functionally characterized,
and what kind of evidence is it based on? This project keeps a gene-by-gene answer
up to date.

## Where the information comes from

- **Baseline: EcoCyc (expert curated).** About 130,000 evidence records come from
  EcoCyc release 30.0 (June 2026), which is curated by people: GO annotations,
  citations with evidence codes (on genes, products, complexes, enzymatic reactions and
  regulation) and the papers cited in EcoCyc's curator summaries.
- **New literature: AI-read papers.** Papers published after the EcoCyc release are
  found in [Europe PMC](https://europepmc.org) (PubMed and preprint servers). Gene
  names are matched with exact letter case in titles and abstracts, and for
  uncharacterized genes also in the open full text of papers about *E. coli*. The
  agent reads each paper's **abstract**, plus the **full text when the paper is open
  access**, and records what kind of evidence it contains. Most decisions rest on
  abstracts alone, so evidence that appears only in the body of a paywalled paper can
  be missed. The agent also gives evidence codes to the papers EcoCyc cites only in
  its curator summaries.

## Evidence categories and classes

Every evidence record is mapped to one category: *direct* (assay of the gene
product), *genetic* (mutant phenotype), *interaction* (specific physical partner),
*high-throughput* (screens, proteomics), *author statement*, *computational*, or
*expression*. Expression patterns, cellular location and preprints are recorded but
**never count as evidence of function**.

This project derives each gene's class from **all** its evidence with one set of rules
(`classify` in `scripts/common.py`):

| Class | Rule |
|---|---|
| Well characterized | direct evidence for a specific molecular function (generic terms such as "protein binding" do not count) |
| Partially characterized | any low-throughput experimental evidence for function or process (direct, genetic or interaction), or high-throughput evidence from at least 2 independent studies |
| Uncharacterized | everything else: a single screen, expression patterns, predictions, statements without data, or nothing |

These rules, and the rules for coding each paper, are **version 1, fixed on 2026-12-29**
(section *Rules* of [`UPDATE_INSTRUCTIONS.md`](UPDATE_INSTRUCTIONS.md)). The agent applies
them to all new literature and cannot change them; a change by the maintainer gets a new
version number and restarts the over-time chart.

The *y-ome* is the partial plus uncharacterized genes. These classes can differ from
**EcoCyc's** own classes ([Moore et al. 2024](https://doi.org/10.1093/nar/gkae857)) and
from the y-ome of **[Ghatak et al. 2019](https://doi.org/10.1093/nar/gkz030)**; both are
kept next to ours for every gene. On the website, clicking a gene in the gene list (or
searching for it) opens a panel that shows
the three classifications, the rule that decided ours, all evidence records with
references, and the AI's notes, so anyone can check whether the evidence is sufficient.
Where our class differs from EcoCyc's, the agent rechecks the gene once (part D of
`UPDATE_INSTRUCTIONS.md`).

## How it stays up to date (fully automated)

- **Daily scan** (GitHub Actions, `.github/workflows/daily.yml`): finds newly indexed
  papers, recomputes the data and rebuilds the website.
- **Weekly scan** (GitHub Actions, `.github/workflows/weekly.yml`): searches the full
  text of papers published in the last 7 days.
- **Review and report** (Claude Code on the maintainer's computer,
  `scripts/local_review.sh`): every day while more than 20 papers wait, and every
  Monday, Claude reviews the waiting papers following
  [`UPDATE_INSTRUCTIONS.md`](UPDATE_INSTRUCTIONS.md) and the script pushes the result.
  On Mondays Claude also writes a report in [`reports/`](reports/).
- The only manual step is importing a new EcoCyc release (it needs a BioCyc licence).

## Current numbers

See the website (`docs/`, served by GitHub Pages), the latest report, or
`data/history.tsv`. For comparison: EcoCyc 30.0 classes 4,542 genes as 2,568 well
characterized, 1,258 partially characterized and 716 uncharacterized (15.8%), and
Ghatak et al. 2019 counted 1,600 of 4,623 genes (34.6%) in the y-ome.

## Repository layout

| Path | Purpose |
|---|---|
| `UPDATE_INSTRUCTIONS.md` | The update procedure that the agent (or a person) follows |
| `data/` | The database: plain tab-separated tables, one row per gene, evidence record or paper |
| `scripts/` | The four Python scripts that build and update `data/` and the website data |
| `reports/` | One Markdown report per weekly update |
| `docs/` | The website (GitHub Pages) |
| `.github/workflows/` | The daily and weekly literature scans (GitHub Actions) |

Each folder has its own README that explains every file in it. A local copy also has a
`databases/` folder with the licensed EcoCyc flat files; `.gitignore` keeps it out of
the repository.

## Running it locally

Only Python 3.9 or later is needed; no packages to install.

```
python scripts/import_ecocyc.py databases/ecocyc/30.0/data   # once per EcoCyc release
python scripts/scan_literature.py abstracts                   # find new papers
python scripts/summarize.py                                   # recompute classes, write website data
python -m http.server -d docs 8000                            # view the site at http://localhost:8000
```

## Setting up GitHub

1. Push this folder to a new GitHub repository.
2. *Settings → Pages*: deploy from branch `main`, folder `/docs`.
3. *Settings → Actions → General → Workflow permissions*: allow read and write.
4. On the computer that runs the reviews: install Claude Code, log in, and run
   `scripts/local_review.sh install`.
No secrets or API keys are needed.

## Licence and attribution

The baseline classes and evidence come from EcoCyc (SRI International); check the
BioCyc licence terms before publishing EcoCyc-derived tables. Literature metadata comes
from Europe PMC. The Ghatak et al. 2019 y-ome list (`data/ghatak2019_yome.tsv`) is
from github.com/zakandrewking/y-ome (MIT licence). Review summaries are written by the
agent in its own words; no abstracts are stored.
