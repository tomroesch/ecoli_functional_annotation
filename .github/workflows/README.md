# .github/workflows/

GitHub Actions that run the literature scans. They need no secrets or API keys,
only "Read and write permissions" for workflows (Settings → Actions → General).
Either can also be started by hand from the Actions tab ("Run workflow").

| File | Purpose |
|---|---|
| `daily.yml` | Every day at 04:17 UTC: scans titles and abstracts of newly indexed papers, continues the full-text backfill while one is pending, recomputes the data and commits (which also updates the website). |
| `weekly.yml` | Every Monday at 05:43 UTC: searches the full text of papers published in the last 7 days for uncharacterized genes, and commits. |

The review of papers and the weekly report are done by Claude Code on the maintainer's
computer (`scripts/local_review.sh`), not here; see `UPDATE_INSTRUCTIONS.md`.
