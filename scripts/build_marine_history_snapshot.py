"""離線匯出已授權 CSV 快照，或在 Docker build 時建立唯讀歷史 DuckDB。"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.marine_history_snapshot import (  # noqa: E402
    SnapshotError,
    build_database_from_csv,
    export_snapshot,
)


DEFAULT_CSV = ROOT / "data/deploy_private/marine_history.csv"
DEFAULT_MANIFEST = ROOT / "data/deploy_private/marine_history_manifest.json"
DEFAULT_DB = ROOT / "data/processed/marine_history/marine_history.duckdb"
EXPECTED_COUNT = 721
EXPECTED_VALID_WAVE_DIRECTION_COUNT = 717
EXPECTED_START = "2026-11-27T23:00:00+08:00"
EXPECTED_END = "2026-12-27T23:00:00+08:00"


def _expected(args: argparse.Namespace) -> dict[str, object]:
    return {
        "record_count": args.expected_count,
        "valid_wave_direction_count": args.expected_valid_wave_direction_count,
        "minimum_observed_at": args.expected_start,
        "maximum_observed_at": args.expected_end,
    }


def _add_integrity_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--expected-count", type=int, default=EXPECTED_COUNT)
    parser.add_argument(
        "--expected-valid-wave-direction-count",
        type=int,
        default=EXPECTED_VALID_WAVE_DIRECTION_COUNT,
    )
    parser.add_argument("--expected-start", default=EXPECTED_START)
    parser.add_argument("--expected-end", default=EXPECTED_END)


def main() -> int:
    parser = argparse.ArgumentParser(description="CWA 小琉球歷史快照離線初始化")
    subparsers = parser.add_subparsers(dest="command", required=True)

    export_parser = subparsers.add_parser("export", help="從本機 DuckDB 唯讀匯出 CSV 快照")
    export_parser.add_argument("--source-db", type=Path, default=DEFAULT_DB)
    export_parser.add_argument("--csv", type=Path, default=DEFAULT_CSV)
    export_parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    export_parser.add_argument(
        "--confirm-license",
        action="store_true",
        help="確認已取得將快照公開再散布的授權；未確認時程式拒絕匯出。",
    )
    _add_integrity_options(export_parser)

    build_parser = subparsers.add_parser("build", help="從 CSV 快照建立 DuckDB")
    build_parser.add_argument("--csv", type=Path, default=DEFAULT_CSV)
    build_parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    build_parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    build_parser.add_argument(
        "--optional",
        action="store_true",
        help="CSV 與 manifest 都不存在時略過建置，讓無歷史資料的其他頁面仍可部署。",
    )
    _add_integrity_options(build_parser)

    args = parser.parse_args()
    try:
        if args.command == "export":
            manifest = export_snapshot(
                args.source_db,
                args.csv,
                args.manifest,
                license_confirmed=args.confirm_license,
                expected=_expected(args),
            )
            print(
                f"HISTORY_CSV_EXPORTED=True rows={manifest['record_count']} "
                f"valid_wave_direction={manifest['valid_wave_direction_count']} "
                f"csv_sha256={manifest['csv_sha256']}"
            )
        else:
            build_database_from_csv(
                args.csv,
                args.manifest,
                args.db,
                expected=_expected(args),
                optional=args.optional,
            )
    except (FileExistsError, OSError, SnapshotError) as exc:
        print(f"HISTORY_SNAPSHOT_ERROR={exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
