"""Compute and print the CMCI market stages from the research database."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from cmci.stages import build_stages  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="CMCI market stage classification")
    parser.add_argument("--db", default=str(ROOT / "data" / "cmci" / "cmci.db"))
    parser.add_argument("--output", default=str(ROOT / "data" / "cmci" / "stages.json"))
    args = parser.parse_args()

    payload = build_stages(args.db)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(
        json.dumps(
            {
                "as_of": payload["as_of"],
                "macro": payload["macro"]["stage"],
                "liquidity": payload["macro"]["liquidity"],
                "stress": payload["macro"]["stress"],
                "crypto": payload["crypto"]["phase"],
                "confidence": payload["crypto"]["confidence"],
                "posture": payload["risk_posture"]["label"],
                "cycle_clock": payload["cycle_clock"],
                "weeks": len(payload["timeline"]),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())