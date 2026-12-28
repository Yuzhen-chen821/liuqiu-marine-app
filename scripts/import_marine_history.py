"""Build/update the local V4.0 DuckDB history database from existing raw files."""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.marine_history import (  # noqa: E402
    initialize_database,
    ingest_source,
    parse_o_b0075_001,
    parse_o_b0075_002,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="匯入小琉球 46714D CWA 歷史海象資料")
    parser.add_argument("--station", default="46714D")
    parser.add_argument("--db", type=Path, default=ROOT / "data/processed/marine_history/marine_history.duckdb")
    parser.add_argument("--zip", type=Path, default=ROOT / "data/raw/marine_history/O-B0075-002.zip")
    parser.add_argument("--json", type=Path, action="append", dest="json_files")
    args = parser.parse_args()
    json_files = args.json_files or [
        ROOT / "data/raw/marine/20261224_235701/O-B0075-001.json",
        ROOT / "data/raw/marine/cwa_buoy_observation.json",
    ]
    sources = [(args.zip, parse_o_b0075_002(args.zip, args.station))]
    for source in json_files:
        sources.append((source, parse_o_b0075_001(source, args.station)))
    conn = initialize_database(args.db)
    try:
        for source_path, parsed in sources:
            result = ingest_source(conn, source_path, parsed, args.station)
            print(f"{source_path}: {result}")
        total = conn.execute("SELECT COUNT(*) FROM marine_observations WHERE station_id = ?", [args.station]).fetchone()[0]
        print(f"DuckDB={args.db} station={args.station} unique_observations={total}")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
