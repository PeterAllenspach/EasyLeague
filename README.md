# EasyLeague

Utility script to download match results from the EasyLeague indoor volleyball site.

## Usage

Run the scraper to fetch the latest results and export them to JSON or CSV:

```bash
python scrape_results.py --output results.json
python scrape_results.py --format csv --output results.csv
```

Options:
- `--url`: results page URL to download (defaults to the indoor volleyball results page).
- `--format`: `json` or `csv` output (default: `json`).
- `--output`: path to the destination file (default: `results.json`).
- `--timeout`: request timeout in seconds (default: `20`).

The scraper uses only the Python standard library and normalizes common columns
(date/time, home team, away team, result, and remarks) so the exported data is
easier to process.
