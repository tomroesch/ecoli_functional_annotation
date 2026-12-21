# E. coli K-12 y-ome tracker

> **This repository is entirely AI-generated and maintained.** The code, the
> database, the website and the weekly reports were written by an AI agent
> (Claude, by Anthropic), and an agent keeps them up to date without human review.
> Treat every call as a pointer to the cited paper, not as curated fact.

How well is each gene of *Escherichia coli* K-12 MG1655 functionally characterized,
and what kind of evidence is it based on? This project keeps a gene-by-gene answer
up to date.

## Where the information comes from

- **Baseline: EcoCyc (expert curated).** Gene classes and about 58,000 evidence
  records come from EcoCyc release 30.0 (June 2026), which is curated by people.
  EcoCyc puts every gene into one of three classes: *well characterized*,
  *partially characterized* or *uncharacterized*
  ([Moore et al. 2024](https://doi.org/10.1093/nar/gkae857)). The *y-ome* is the
  partial plus uncharacterized genes ([Ghatak et al. 2019](https://doi.org/10.1093/nar/gkz030)).
- **New literature: AI-read papers.** Papers published after the EcoCyc release are
  found in [Europe PMC](https://europepmc.org) (PubMed and preprint servers). Gene
  names are matched with exact letter case in titles and abstracts, and for
  uncharacterized genes also in the open full text of papers about *E. coli*. The
  agent then reads each paper's **abstract**, plus the **full text when the paper is
  open access**, and records what kind of evidence it contains. Most decisions rest on abstracts alone, so evidence that appears only in
  the body of a paywalled paper can be missed.

## Comparing evidence between genes

Every evidence record, from EcoCyc or from new papers, is mapped to one of six
categories: *direct* (assay of the gene product), *genetic* (mutant phenotype),
*interaction/expression*, *high-throughput*, *author statement* and *computational*.
For each gene the database counts records per category and keeps the strongest
category that supports a function or process. New evidence can upgrade a gene's class
by fixed rules (in `scripts/common.py`), and evidence from preprints is shown but does
not change a class. Every gene above *uncharacterized* must have evidence on record:
papers that EcoCyc cites only in its curator summaries are read by the agent and given
an evidence code, and a gene for which no evidence can be found anywhere (GO code ND)
counts as uncharacterized, with EcoCyc's class shown next to it.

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
`data/history.tsv`. At the EcoCyc 30.0 baseline, 4,542 genes are classified:
2,568 well characterized, 1,258 partially characterized and 716 uncharacterized (15.8%).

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
from Europe PMC. Review summaries are written by the agent in its own words; no
abstracts are stored.
