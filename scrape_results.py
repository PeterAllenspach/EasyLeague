"""Fetch and parse match results from the EasyLeague results page.

This script downloads the HTML from the EasyLeague results page, finds the first
HTML table with header cells, and exports the rows to JSON or CSV. Column names
are normalized using simple heuristics so the output is easier to consume.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import urllib.error
import urllib.request
from html.parser import HTMLParser
from pathlib import Path
from typing import Dict, Iterable, List, Sequence, Tuple

DEFAULT_URL = "http://indoorvolley.easyleague.ch/index.php?id=results"
DEFAULT_OUTPUT = "results.json"
DEFAULT_FORMAT = "json"

TableCell = Tuple[str, bool]  # (cell_text, is_header)
TableRow = List[TableCell]
Table = List[TableRow]


class SimpleTableParser(HTMLParser):
    """Minimal HTML table parser that captures cell text and header status."""

    def __init__(self) -> None:
        super().__init__()
        self.tables: List[Table] = []
        self._table_stack: List[Table] = []
        self._current_cell_text: List[str] | None = None
        self._current_cell_is_header = False

    def handle_starttag(self, tag: str, attrs) -> None:  # type: ignore[override]
        if tag == "table":
            self._table_stack.append([])
        elif tag == "tr" and self._table_stack:
            self._table_stack[-1].append([])
        elif tag in {"td", "th"} and self._table_stack and self._table_stack[-1]:
            self._current_cell_text = []
            self._current_cell_is_header = tag == "th"

    def handle_data(self, data: str) -> None:  # type: ignore[override]
        if self._current_cell_text is not None:
            self._current_cell_text.append(data)

    def handle_endtag(self, tag: str) -> None:  # type: ignore[override]
        if tag in {"td", "th"} and self._current_cell_text is not None:
            cell_text = "".join(self._current_cell_text).strip()
            if self._table_stack and self._table_stack[-1]:
                self._table_stack[-1][-1].append((cell_text, self._current_cell_is_header))
            self._current_cell_text = None
        elif tag == "table" and self._table_stack:
            self.tables.append(self._table_stack.pop())


def fetch_html(url: str, timeout: int = 20) -> str:
    """Fetch HTML from ``url`` using only the standard library."""
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (compatible; EasyLeagueScraper/1.0)",
            "Accept-Language": "en-US,en;q=0.9",
        },
    )

    with urllib.request.urlopen(request, timeout=timeout) as response:  # nosec: B310
        charset = response.headers.get_content_charset() or "utf-8"
        return response.read().decode(charset, errors="replace")


def find_results_table(tables: Sequence[Table]) -> Tuple[Table, List[str]]:
    """Return the first table with header cells and its header labels."""
    for table in tables:
        header_row = next((row for row in table if any(cell[1] for cell in row)), None)
        if header_row:
            headers = [cell[0] for cell in header_row if cell[0]]
            if headers:
                return table, headers
    raise ValueError("No table with headers found in the page")


def build_header_map(headers: Sequence[str]) -> Dict[int, str]:
    """Map table column indices to normalized field names."""
    normalized: Dict[int, str] = {}
    for idx, header in enumerate(headers):
        label = header.lower()
        if any(key in label for key in ("datum", "date", "zeit", "time")):
            normalized[idx] = "date_time"
        elif any(key in label for key in ("heim", "home")):
            normalized[idx] = "home_team"
        elif any(key in label for key in ("gast", "away")):
            normalized[idx] = "away_team"
        elif "result" in label or "res" in label:
            normalized[idx] = "result"
        elif any(key in label for key in ("halle", "venue", "ort")):
            normalized[idx] = "location"
        elif any(key in label for key in ("bem", "note", "remark")):
            normalized[idx] = "remarks"

    default_order = [
        "date_time",
        "home_team",
        "away_team",
        "result",
        "remarks",
    ]

    for idx in range(max(len(headers), len(default_order))):
        if idx not in normalized:
            normalized[idx] = default_order[idx] if idx < len(default_order) else f"column_{idx}"

    return normalized


def parse_rows(table: Table, header_map: Dict[int, str]) -> List[Dict[str, str]]:
    """Convert table rows to dictionaries using the provided header map."""
    entries: List[Dict[str, str]] = []
    for row in table:
        if any(cell[1] for cell in row):
            continue
        cells = [cell[0] for cell in row if cell[0] or cell[0] == ""]
        if not cells:
            continue
        record: Dict[str, str] = {}
        for idx, value in enumerate(cells):
            key = header_map.get(idx, f"column_{idx}")
            if key in record:
                key = f"{key}_{idx}"
            record[key] = value
        entries.append(record)
    return entries


def write_json(entries: Iterable[Dict[str, str]], output_path: Path) -> None:
    output_path.write_text(json.dumps(list(entries), ensure_ascii=False, indent=2))


def write_csv(entries: Sequence[Dict[str, str]], output_path: Path) -> None:
    if not entries:
        output_path.write_text("")
        return

    fieldnames = list(entries[0].keys())
    with output_path.open("w", newline="", encoding="utf-8") as csvfile:
        writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(entries)


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--url",
        default=DEFAULT_URL,
        help="Results page URL to fetch (default: %(default)s)",
    )
    parser.add_argument(
        "--format",
        choices=["json", "csv"],
        default=DEFAULT_FORMAT,
        help="Output format (default: %(default)s)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(DEFAULT_OUTPUT),
        help="Path to save the parsed results",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=20,
        help="Request timeout in seconds (default: %(default)s)",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)

    try:
        html = fetch_html(args.url, timeout=args.timeout)
    except urllib.error.HTTPError as exc:
        print(f"Failed to download {args.url}: HTTP {exc.code} - {exc.reason}", file=sys.stderr)
        return 1
    except urllib.error.URLError as exc:
        print(f"Network error while accessing {args.url}: {exc.reason}", file=sys.stderr)
        return 1

    parser = SimpleTableParser()
    parser.feed(html)
    table, headers = find_results_table(parser.tables)
    header_map = build_header_map(headers)
    entries = parse_rows(table, header_map)

    if args.format == "json":
        write_json(entries, args.output)
    else:
        write_csv(entries, args.output)

    print(f"Parsed {len(entries)} rows from {args.url} → {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
