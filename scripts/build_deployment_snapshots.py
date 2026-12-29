"""驗證授權部署快照並在 Docker builder stage 離線整理資料。"""
from __future__ import annotations

import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.deployment_snapshots import (  # noqa: E402
    DeploymentSnapshotError,
    build_bundle,
)


def main() -> int:
    parser = argparse.ArgumentParser(description="V5.3 離線部署快照驗證與初始化")
    parser.add_argument("--input-dir", type=Path, default=ROOT / "data/deploy_private")
    parser.add_argument("--manifest", type=Path, default=ROOT / "data/deploy_private/deployment_manifest.json")
    parser.add_argument("--snapshot-output", type=Path, default=ROOT / "data/processed/deployment_snapshots")
    parser.add_argument("--history-db", type=Path, default=ROOT / "data/processed/marine_history/marine_history.duckdb")
    parser.add_argument("--optional", action="store_true", help="沒有任何授權輸入時略過，不建立空資料。")
    args = parser.parse_args()
    try:
        result = build_bundle(args.input_dir, args.manifest, args.snapshot_output, args.history_db,
                              optional=args.optional)
    except (ValueError, FileExistsError, OSError) as exc:
        print(f"DEPLOYMENT_SNAPSHOT_ERROR={exc}", file=sys.stderr)
        return 2
    if result["status"] == "absent":
        print("DEPLOYMENT_SNAPSHOTS=ABSENT; API calls=0; history database not created")
    else:
        print("DEPLOYMENT_SNAPSHOTS=BUILT; CWA/TDX API calls=0; "
              f"snapshot_files={result['snapshot_files']}; history_rows={result['history_records']}; "
              f"valid_wave_direction={result['history_valid_wave_direction']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
