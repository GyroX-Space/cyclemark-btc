"""Compare Yahoo and Binance market series and write the D2 report."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from cmci.market_comparison import build_report, write_outputs  # noqa: E402
from cmci.registry import Registry  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="CMCI D2 market comparison")
    parser.add_argument("--db", default=str(ROOT / "data" / "cmci" / "cmci.db"))
    parser.add_argument(
        "--json", default=str(ROOT / "data" / "cmci" / "market-comparison.json")
    )
    parser.add_argument(
        "--markdown", default=str(ROOT / "docs" / "cmci-market-comparison.md")
    )
    args = parser.parse_args()

    registry = Registry(args.db)
    try:
        report = build_report(registry)
        json_path, markdown_path = write_outputs(report, args.json, args.markdown)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        print(f"\njson={json_path}\nmarkdown={markdown_path}")
        return 0
    finally:
        registry.close()


if __name__ == "__main__":
    raise SystemExit(main())