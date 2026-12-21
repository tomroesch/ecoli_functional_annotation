# data/

The database, as plain tab-separated tables that can be opened in any spreadsheet
program. Scripts in `scripts/` write these files. During reviews, the agent edits only
`evidence.tsv` and `literature.tsv` (see `UPDATE_INSTRUCTIONS.md`).

| File | One row per | Contents |
|---|---|---|
| `genes.tsv` | gene (4,688) | Identifiers, product; `class` = this project's class, derived from all evidence by the rules in `scripts/common.py`, with `class_reason` saying why; `ecocyc_class` (EcoCyc's class) and `ghatak_2019` (y-ome call of Ghatak et al. 2019) for comparison; strongest evidence for function; evidence counts per category; EcoCyc references and new papers. Recomputed by `summarize.py`. |
| `evidence.tsv` | evidence record | Gene, source, evidence code, category, GO aspect (F function, P process, C component), GO term, reference, year, note. Sources: `ecocyc_go` (EcoCyc GO annotation), `ecocyc` (EcoCyc citation with an evidence code, including those on complexes, enzymatic reactions and regulation), `ecocyc_summary` (paper cited in EcoCyc's curator summary, no evidence code, counted as author statement), `ecocyc_typed` (such a paper read by this project's agent and given an evidence code; never changes a class) and `literature` (new papers curated by this project; can change a class, including code ND = searched, no evidence found). |
| `literature.tsv` | paper or preprint | Papers found by the literature scan since the baseline: identifiers, title, journal, date, matched genes, priority (class of the least characterized matched gene), review status, review date and a one-sentence summary. |
| `history.tsv` | update (date) | Gene counts per class (this project's classes; before 2026-12-21, EcoCyc's classes with literature upgrades), papers tracked and reviewed, genes whose class differs from EcoCyc's, and the review backlog after each run. |
| `go_terms.tsv` | GO term | Names of the GO terms used in `evidence.tsv`, from EcoCyc. Rewritten by `import_ecocyc.py`. |
| `ghatak2019_yome.tsv` | gene | The y-ome list of Ghatak et al. 2019 (NAR, doi:10.1093/nar/gkz030), copied unchanged from their repository github.com/zakandrewking/y-ome (MIT licence, data/yome-genes.tsv). |
| `ecocyc_references.tsv` | gene–paper pair | Every PubMed id EcoCyc cites for each gene. Used to skip papers EcoCyc has already curated. Rewritten by `import_ecocyc.py`. |
| `state.json` | — | EcoCyc version in use and the date each literature scan last ran. |

Review statuses in `literature.tsv`: `new` (not yet reviewed), `mention` (counted, not
reviewed: only well-characterized genes or typing markers such as *yjaA* matched),
`in_ecocyc` (already cited by EcoCyc for the matched genes), `relevant`,
`not_relevant`, `unclear` (needs a human decision).
