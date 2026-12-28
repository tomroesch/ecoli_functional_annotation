# scripts/

Python 3 scripts (standard library only) and one shell script. Run them from the repository root.

| File | Purpose |
|---|---|
| `common.py` | Shared definitions: file paths, table columns, how evidence codes map to the six evidence categories, and the rules that assign each gene its class. Read this file to understand how genes are compared. |
| `import_ecocyc.py` | Builds `data/genes.tsv` and the EcoCyc part of `data/evidence.tsv` from an EcoCyc flat-file release. Run once per EcoCyc release; curated literature evidence is kept. |
| `scan_literature.py` | Searches Europe PMC for papers and preprints that name E. coli genes and adds them to `data/literature.tsv`. Modes: `abstracts` (daily; titles and abstracts of newly indexed papers) and `fulltext` (weekly; full text of papers published in the last 7 days, uncharacterized genes only, where every hit is confirmed case-sensitively against the paper's text from NCBI PubMed/PMC). Gene names are always matched with exact case (*yeaR*/*YeaR*, never "year"). |
| `local_review.sh` | Runs the Claude review on the maintainer's Mac and pushes the result: `install` schedules it (launchd, at 09:07, 13:07 and 18:07; each slot works only if there is something to do and saves work an interrupted run left behind), `uninstall` removes it, no argument runs it once now. Uses Claude Code with a Claude account login, no API key. |
| `summarize.py` | Checks curated rows, recomputes the summary columns and classes in `data/genes.tsv`, adds today's row to `data/history.tsv` and writes `docs/data.json` for the website. Run after every change to the data. `--backlog` only prints how many papers wait for review; `--todo` lists genes whose evidence still needs work (part D of the instructions). |
