"""授權確認後才可建立的離線部署資料包。"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
from datetime import datetime

from services import marine_api, tide_api, wave_watch_api
from services.marine_history_snapshot import build_database_from_csv


SNAPSHOT_FILES = {
    "marine": ("marine_46714d.json", "O-B0075-001"),
    "tide": ("tide_liuqiu.json", "F-A0021-001"),
    "wave_watch": ("wave_watch_liuqiu.zip", "TDX Wave_Watch"),
}
HISTORY_CSV = "marine_history.csv"
HISTORY_MANIFEST = "marine_history_manifest.json"
HISTORY_DB = "marine_history.duckdb"
HISTORY_EXPECTED = {
    "record_count": 721,
    "valid_wave_direction_count": 717,
    "minimum_observed_at": "2026-11-27T23:00:00+08:00",
    "maximum_observed_at": "2026-12-27T23:00:00+08:00",
}


class DeploymentSnapshotError(ValueError):
    """部署快照未符合授權、雜湊或資料完整性條件。"""


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _read_manifest(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DeploymentSnapshotError("部署來源 manifest 無法讀取或格式錯誤。") from exc
    if not isinstance(data, dict) or data.get("schema_version") != 1:
        raise DeploymentSnapshotError("部署來源 manifest 版本不支援。")
    entries = data.get("datasets")
    allowed = {"marine", "tide", "wave_watch", "history"}
    if not isinstance(entries, dict) or not entries or not set(entries).issubset(allowed):
        raise DeploymentSnapshotError("manifest datasets 必須列出一種以上受支援資料，且不可包含未知類型。")
    return data


def _validate_entry(entry: object, expected_filename: str, expected_product: str,
                    input_dir: Path) -> Path:
    if not isinstance(entry, dict):
        raise DeploymentSnapshotError("來源 manifest 項目格式錯誤。")
    if entry.get("license_status") != "confirmed" or not str(entry.get("license_basis", "")).strip():
        raise DeploymentSnapshotError("資料公開部署授權尚未確認；拒絕建立部署資料。")
    if entry.get("filename") != expected_filename:
        raise DeploymentSnapshotError("manifest 檔名不符合部署資料契約。")
    if entry.get("source_product") != expected_product:
        raise DeploymentSnapshotError("manifest 產品名稱不符合部署資料契約。")
    if not str(entry.get("source_url", "")).startswith("https://"):
        raise DeploymentSnapshotError("manifest 缺少 HTTPS 官方來源網址。")
    if not str(entry.get("attribution", "")).strip():
        raise DeploymentSnapshotError("manifest 缺少來源標示文字。")
    retrieved_at = entry.get("retrieved_at")
    try:
        parsed_time = datetime.fromisoformat(str(retrieved_at).replace("Z", "+00:00"))
    except ValueError as exc:
        raise DeploymentSnapshotError("manifest 取得時間不是有效 ISO 時間。") from exc
    if parsed_time.tzinfo is None:
        raise DeploymentSnapshotError("manifest 取得時間必須包含時區。")
    path = input_dir / expected_filename
    if not path.is_file():
        raise DeploymentSnapshotError("manifest 指定的部署快照檔案不存在。")
    expected_hash = str(entry.get("sha256", "")).lower()
    if len(expected_hash) != 64 or any(char not in "0123456789abcdef" for char in expected_hash):
        raise DeploymentSnapshotError("manifest SHA-256 格式錯誤。")
    if _sha256(path) != expected_hash:
        raise DeploymentSnapshotError("部署快照 SHA-256 與 manifest 不一致。")
    return path


def validate_bundle(input_dir: str | Path, manifest_path: str | Path) -> dict:
    """驗證四類部署輸入；只讀檔，不呼叫 CWA、TDX 或 Token API。"""
    root = Path(input_dir)
    manifest = _read_manifest(Path(manifest_path))
    entries = manifest["datasets"]
    validated: dict[str, Path] = {}
    for dataset in ("marine", "tide", "wave_watch"):
        if dataset in entries:
            filename, product = SNAPSHOT_FILES[dataset]
            validated[dataset] = _validate_entry(entries[dataset], filename, product, root)

    if "history" in entries:
        history = entries["history"]
        if not isinstance(history, dict):
            raise DeploymentSnapshotError("history manifest 項目格式錯誤。")
        if history.get("license_status") != "confirmed" or not str(history.get("license_basis", "")).strip():
            raise DeploymentSnapshotError("歷史資料公開部署授權尚未確認；拒絕建立部署資料。")
        if history.get("filename") != HISTORY_CSV or history.get("source_manifest") != HISTORY_MANIFEST:
            raise DeploymentSnapshotError("歷史資料檔名不符合部署資料契約。")
        if history.get("source_product") not in {"O-B0075-001", "O-B0075-002", "O-B0075-001、O-B0075-002"}:
            raise DeploymentSnapshotError("歷史資料來源產品代碼不符合部署資料契約。")
        if not str(history.get("attribution", "")).strip():
            raise DeploymentSnapshotError("歷史資料 manifest 缺少授權要求的來源標示。")
        if not history.get("source_urls") or any(not str(url).startswith("https://") for url in history["source_urls"]):
            raise DeploymentSnapshotError("歷史資料 manifest 缺少官方來源網址。")
        for name, hash_field in ((HISTORY_CSV, "sha256"), (HISTORY_MANIFEST, "source_manifest_sha256")):
            path = root / name
            if not path.is_file():
                raise DeploymentSnapshotError("歷史 CSV 或其來源 manifest 不存在。")
            digest = str(history.get(hash_field, "")).lower()
            if len(digest) != 64 or any(char not in "0123456789abcdef" for char in digest):
                raise DeploymentSnapshotError("歷史資料 SHA-256 格式錯誤。")
            if _sha256(path) != digest:
                raise DeploymentSnapshotError("歷史資料或來源 manifest SHA-256 不一致。")
        try:
            history_source_manifest = json.loads((root / HISTORY_MANIFEST).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise DeploymentSnapshotError("歷史來源 manifest 無法解析。") from exc
        top_products = sorted(str(history["source_product"]).split("、"))
        inner_products = sorted(str(item) for item in history_source_manifest.get("source_products", []))
        if top_products != inner_products:
            raise DeploymentSnapshotError("統一 manifest 與歷史來源 manifest 的產品代碼不一致。")
        validated["history"] = root / HISTORY_CSV
        validated["history_manifest"] = root / HISTORY_MANIFEST

    secrets = tuple(os.getenv(key, "") for key in (
        "CWA_API_KEY", "TDX_CLIENT_ID", "TDX_CLIENT_SECRET", "TDX_WAVE_WATCH_URL",
    ))
    parsed: dict[str, dict] = {}
    try:
        if "marine" in validated:
            marine = marine_api.parse_response(json.loads(validated["marine"].read_text(encoding="utf-8-sig")))
            if marine.get("station_id") != marine_api.STATION_ID:
                raise DeploymentSnapshotError("海象快照未通過小琉球浮標測站驗證。")
            parsed["marine"] = marine
        if "tide" in validated:
            tide = tide_api.parse_response(json.loads(validated["tide"].read_text(encoding="utf-8-sig")))
            if str(tide.get("location_id")) != tide_api.LOCATION_ID:
                raise DeploymentSnapshotError("潮汐快照未通過琉球鄉地點驗證。")
            parsed["tide"] = tide
        if "wave_watch" in validated:
            wave = wave_watch_api.parse_archive(validated["wave_watch"].read_bytes(), credentials=secrets)
            if not wave.get("liuqiu_match_count") or not (wave.get("liuqiu_monitoring") or {}).get("name"):
                raise DeploymentSnapshotError("長浪快照未包含可核對的小琉球監測圖徵。")
            parsed["wave_watch"] = wave
    except DeploymentSnapshotError:
        raise
    except (OSError, ValueError) as exc:
        raise DeploymentSnapshotError("快照內容格式驗證失敗；未建立部署輸出。") from exc
    return {"paths": validated, **parsed}


def build_bundle(input_dir: str | Path, manifest_path: str | Path,
                 snapshot_output_dir: str | Path, history_db_path: str | Path,
                 *, optional: bool = False,
                 expected_history: dict | None = None) -> dict:
    """離線驗證並建立部署輸出；輸入缺失時 optional 模式不建立空資料。"""
    root = Path(input_dir)
    manifest = Path(manifest_path)
    known_inputs = [root / item[0] for item in SNAPSHOT_FILES.values()]
    known_inputs += [root / HISTORY_CSV, root / HISTORY_MANIFEST]
    any_input = manifest.exists() or any(path.exists() for path in known_inputs)
    if not any_input and optional:
        return {"status": "absent", "api_calls": 0, "outputs": []}
    if not manifest.is_file():
        raise DeploymentSnapshotError("有部署輸入但缺少統一來源 manifest。")
    result = validate_bundle(root, manifest)
    has_snapshots = any(dataset in result["paths"] for dataset in SNAPSHOT_FILES)
    has_history = "history" in result["paths"]
    snapshot_out, history_out = Path(snapshot_output_dir), Path(history_db_path)
    if has_snapshots and snapshot_out.exists() and any(snapshot_out.iterdir()):
        raise FileExistsError("部署快照輸出目錄已有檔案；拒絕覆寫。")
    if has_history and history_out.exists():
        raise FileExistsError("歷史 DuckDB 已存在；拒絕覆寫。")
    if has_snapshots:
        snapshot_out.parent.mkdir(parents=True, exist_ok=True)
    if has_history:
        history_out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="v53-deployment-") as temp_text:
        temp = Path(temp_text)
        staged_snapshots = None
        if has_snapshots or has_history:
            staged_snapshots = temp / "deployment_snapshots"
            staged_snapshots.mkdir()
            shutil.copyfile(manifest, staged_snapshots / "deployment_manifest.json")
        if has_snapshots:
            for dataset, (filename, _) in SNAPSHOT_FILES.items():
                if dataset in result["paths"]:
                    shutil.copyfile(result["paths"][dataset], staged_snapshots / filename)
        staged_db = None
        if has_history:
            if staged_snapshots is None:
                staged_snapshots = temp / "deployment_snapshots"
                staged_snapshots.mkdir()
            shutil.copyfile(result["paths"]["history_manifest"], staged_snapshots / HISTORY_MANIFEST)
            staged_db = temp / HISTORY_DB
            build_database_from_csv(
                result["paths"]["history"], result["paths"]["history_manifest"], staged_db,
                expected=expected_history or HISTORY_EXPECTED,
            )
        if staged_snapshots is not None:
            snapshot_out.mkdir(parents=True, exist_ok=True)
            for child in staged_snapshots.iterdir():
                os.replace(child, snapshot_out / child.name)
        if staged_db is not None:
            os.replace(staged_db, history_out)
    return {
        "status": "built",
        "api_calls": 0,
        "snapshot_files": sum(dataset in result["paths"] for dataset in SNAPSHOT_FILES),
        "history_db": HISTORY_DB if has_history else None,
        "history_records": (expected_history or HISTORY_EXPECTED)["record_count"] if has_history else None,
        "history_valid_wave_direction": (expected_history or HISTORY_EXPECTED)["valid_wave_direction_count"] if has_history else None,
    }
