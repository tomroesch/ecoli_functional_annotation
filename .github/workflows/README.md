# .github/workflows/

GitHub Actions that keep the project up to date without anyone running anything.
Both need the repository secret `ANTHROPIC_API_KEY` (for Claude) and write permission
for workflows. Either can also be started by hand from the Actions tab ("Run workflow").

| File | Purpose |
|---|---|
| `daily.yml` | Every day at 04:17 UTC: scans titles and abstracts of newly indexed papers, continues the full-text backfill while one is pending, and—only while more than 20 papers wait for review—has Claude review up to 150 of them. Then commits, which also updates the website. |
| `weekly.yml` | Every Monday at 05:43 UTC: searches the full text of papers published in the last 7 days for uncharacterized genes, has Claude review the waiting papers and write the weekly report in `reports/`, then commits. |
