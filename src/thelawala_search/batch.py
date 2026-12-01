"""Batch search CLI and runner for Thelawala Grocery Search."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence

if __package__ is None or __package__ == "":
    _SRC_DIR = Path(__file__).resolve().parents[1]
    if str(_SRC_DIR) not in sys.path:
        sys.path.insert(0, str(_SRC_DIR))

from thelawala_search.engine import SearchEngine


def run_batch(
    input_path: Path | str,
    output_path: Path | str,
    engine: SearchEngine | None = None,
    catalog_path: Path | str = Path("data/catalog.csv"),
    inventory_path: Path | str = Path("data/inventory.csv"),
    log_path: Path | str | None = Path("data/search_log.jsonl"),
    limit: int = 10,
) -> int:
    """Run search queries from a text file and write JSONL results.

    Returns the number of queries processed.
    """
    in_file = Path(input_path)
    if not in_file.exists() or not in_file.is_file():
        raise FileNotFoundError(f"Batch input file not found: {in_file}")

    search_engine = engine or SearchEngine.from_files(
        catalog_path=catalog_path,
        inventory_path=inventory_path,
        log_path=log_path,
    )

    raw_text = in_file.read_text(encoding="utf-8")
    queries = raw_text.splitlines()

    out_file = Path(output_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)

    capped_limit = max(1, min(limit, 10))
    with out_file.open("w", encoding="utf-8") as handle:
        for query in queries:
            results = search_engine.search(query, limit=capped_limit)
            record = {"query": query, "results": results}
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")

    return len(queries)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Run batch grocery search queries and write JSONL output."
    )
    parser.add_argument(
        "-i",
        "--input",
        required=True,
        help="Path to input text file containing one query per line.",
    )
    parser.add_argument(
        "-o",
        "--output",
        required=True,
        help="Path to output JSONL file.",
    )
    parser.add_argument(
        "--catalog",
        default="data/catalog.csv",
        help="Path to catalog CSV file (default: data/catalog.csv).",
    )
    parser.add_argument(
        "--inventory",
        default="data/inventory.csv",
        help="Path to inventory CSV file (default: data/inventory.csv).",
    )
    parser.add_argument(
        "--log",
        default="data/search_log.jsonl",
        help="Path to search log JSONL file (default: data/search_log.jsonl).",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=10,
        help="Maximum results per query, up to 10 (default: 10).",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point for batch search."""
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        run_batch(
            input_path=args.input,
            output_path=args.output,
            catalog_path=args.catalog,
            inventory_path=args.inventory,
            log_path=args.log,
            limit=args.limit,
        )
    except (FileNotFoundError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
