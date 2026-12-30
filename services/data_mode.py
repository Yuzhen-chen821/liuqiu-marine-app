"""全站 Live／Snapshot 資料路由；快照路徑完全離線。"""
from __future__ import annotations

import json
import os
from datetime import datetime
from functools import lru_cache
from pathlib import Path

from services import marine_api, tide_api, wave_watch_api

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEPLOYMENT_SNAPSHOT_ROOT = PROJECT_ROOT / "data" / "processed" / "deployment_snapshots"
LOCAL_SNAPSHOT_ROOT = PROJECT_ROOT / "data" / "raw" / "marine"
DEFAULT_SNAPSHOT_ROOT = LOCAL_SNAPSHOT_ROOT
SNAPSHOT_MODE = "snapshot"
LIVE_MODE = "live"
DATASETS = ("marine", "tide", "wave_watch")
TAB_DATASETS = {
    0: ("marine", "tide", "wave_watch"),
    1: ("marine", "wave_watch"),
    2: ("tide",),
    3: ("wave_watch",),
    4: ("marine",),
    5: (),
}


def datasets_for_tab(tab_index: int) -> tuple[str, ...]:
    """回傳該頁需要的即時資料；歷史查詢不會進入 API service。"""
    return TAB_DATASETS.get(tab_index, ())


def resolve_mode(value: str | None) -> str:
    """解析 MARINE_DATA_MODE；未設定或無效時以 Snapshot 保守啟動。"""
    normalized = (value or "").strip().lower()
    return normalized if normalized in {SNAPSHOT_MODE, LIVE_MODE} else SNAPSHOT_MODE


def default_mode() -> str:
    return resolve_mode(os.getenv("MARINE_DATA_MODE"))


def has_invalid_environment_mode() -> bool:
    value = os.getenv("MARINE_DATA_MODE")
    return bool(value and value.strip().lower() not in {SNAPSHOT_MODE, LIVE_MODE})


def _latest(pattern: str, root: Path) -> Path | None:
    candidates = [path for path in root.rglob(pattern) if path.is_file()]
    return max(candidates, key=lambda path: path.stat().st_mtime) if candidates else None


def _snapshot_path(dataset: str, root: Path) -> Path | None:
    deployed_names = {
        "marine": ("marine_46714d.json", "O-B0075-001.json", "cwa_buoy_observation.json"),
        "tide": ("tide_liuqiu.json", "F-A0021-001.json"),
        "wave_watch": ("wave_watch_liuqiu.zip", "tdx_wave_watch_*.zip"),
    }
    for name in deployed_names[dataset]:
        path = _latest(name, root)
        if path is not None:
            return path
    return None


def _captured_at(path: Path) -> str:
    # 這是本機檔案修改時間，不宣稱為 API 擷取時間。
    return datetime.fromtimestamp(path.stat().st_mtime).astimezone().isoformat(timespec="seconds")


def _manifest_retrieved_at(dataset: str, root: Path) -> str | None:
    """讀取部署 manifest 的來源擷取時間；無效或本機原始檔不提供時回傳 None。"""
    manifest_path = root / "deployment_manifest.json"
    if not manifest_path.is_file():
        return None
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        value = manifest.get("datasets", {}).get(dataset, {}).get("retrieved_at")
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (OSError, AttributeError, TypeError, ValueError, json.JSONDecodeError):
        return None
    if parsed.tzinfo is None:
        return None
    return str(value).strip()


def _unavailable(dataset: str, root: Path) -> dict:
    return {
        "data": None,
        "mode": SNAPSHOT_MODE,
        "snapshot_available": False,
        "snapshot_source_file": None,
        "snapshot_file_time": None,
        "snapshot_retrieved_at": None,
        "snapshot_file_modified_at": None,
        "snapshot_time_source": None,
        "last_successful_fetch_at": None,
        "stale": False,
        "from_cache": True,
        "last_error": f"本機快照目錄沒有可讀取的 {dataset} 資料。快照模式不會改呼叫 API。",
        "counts": {"attempts": 0, "http_responses": 0, "successful_parses": 0, "skipped": 0,
                   "api_request_attempts": 0, "token_attempts": 0},
    }


def _wrap(dataset: str, data: dict, path: Path, root: Path) -> dict:
    retrieved_at = _manifest_retrieved_at(dataset, root)
    file_modified_at = _captured_at(path)
    return {
        "data": data,
        "mode": SNAPSHOT_MODE,
        "snapshot_available": True,
        "snapshot_source_file": path.name,
        # Keep snapshot_file_time as a compatibility alias for older callers;
        # new display code uses the explicitly named fields below.
        "snapshot_file_time": file_modified_at,
        "snapshot_retrieved_at": retrieved_at,
        "snapshot_file_modified_at": file_modified_at,
        "snapshot_time_source": "manifest.retrieved_at" if retrieved_at else "file_mtime_only",
        "last_successful_fetch_at": None,
        "stale": False,
        "from_cache": True,
        "last_error": None,
        "counts": {"attempts": 0, "http_responses": 0, "successful_parses": 0, "skipped": 0,
                   "api_request_attempts": 0, "token_attempts": 0},
        "snapshot_dataset": dataset,
    }


@lru_cache(maxsize=12)
def _load_snapshot_cached(dataset: str, root_text: str) -> dict:
    root = Path(root_text)
    if dataset == "marine":
        path = _snapshot_path(dataset, root)
        if path is None:
            return _unavailable(dataset, root)
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
        return _wrap(dataset, marine_api.parse_response(payload), path, root)
    if dataset == "tide":
        path = _snapshot_path(dataset, root)
        if path is None:
            return _unavailable(dataset, root)
        payload = json.loads(path.read_text(encoding="utf-8-sig"))
        data = tide_api.parse_response(payload)
        # LocationId 已在官方查詢及既有驗證中確認；補正快照字串編碼異常。
        if data.get("location_id") == tide_api.LOCATION_ID:
            data["location_name"] = tide_api.LOCATION_NAME
        return _wrap(dataset, data, path, root)
    if dataset == "wave_watch":
        path = _snapshot_path(dataset, root)
        if path is None:
            return _unavailable(dataset, root)
        data = wave_watch_api.parse_archive(path.read_bytes())
        return _wrap(dataset, data, path, root)
    raise ValueError(f"未知資料集：{dataset}")


def load_snapshot(dataset: str, root: str | Path | None = None, reload: bool = False) -> dict:
    """從既有本機快照離線讀取；不會呼叫任何 CWA／TDX 方法。"""
    if dataset not in DATASETS:
        raise ValueError(f"未知資料集：{dataset}")
    if root is not None:
        snapshot_root = Path(root)
    else:
        snapshot_root = DEPLOYMENT_SNAPSHOT_ROOT if _snapshot_path(dataset, DEPLOYMENT_SNAPSHOT_ROOT) else DEFAULT_SNAPSHOT_ROOT
    key = (dataset, str(snapshot_root.resolve()))
    if reload:
        _load_snapshot_cached.cache_clear()
    try:
        return _load_snapshot_cached(*key)
    except Exception as exc:
        result = _unavailable(dataset, snapshot_root)
        result["last_error"] = f"快照讀取／解析失敗：{type(exc).__name__}。快照模式不會改呼叫 API。"
        return result


def get_dataset(mode: str, dataset: str, force_refresh: bool = False,
                snapshot_root: str | Path | None = None) -> dict:
    """將單一資料集路由到快照或既有共用 Live TTL 快取。"""
    if mode == SNAPSHOT_MODE:
        return load_snapshot(dataset, root=snapshot_root, reload=force_refresh)
    if mode != LIVE_MODE:
        raise ValueError("資料模式只接受 live 或 snapshot")
    if dataset == "marine":
        return marine_api.get_marine_data(force_refresh=force_refresh)
    if dataset == "tide":
        return tide_api.get_tide_data(force_refresh=force_refresh)
    if dataset == "wave_watch":
        return wave_watch_api.get_wave_watch_data(force_refresh=force_refresh)
    raise ValueError(f"未知資料集：{dataset}")


def get_bundle(mode: str, force_refresh: bool = False,
               snapshot_root: str | Path | None = None) -> dict[str, dict]:
    """一次載入全站三組資料；Snapshot 路徑只讀檔，Live 路徑使用既有 TTL。"""
    return {dataset: get_dataset(mode, dataset, force_refresh, snapshot_root) for dataset in DATASETS}


def get_page_bundle(mode: str, tab_index: int, force_refresh: bool = False) -> dict[str, dict]:
    """只取得目前頁面所需的資料，避免 Live 模式預先打用不到的 API。"""
    return {
        dataset: get_dataset(mode, dataset, force_refresh)
        for dataset in datasets_for_tab(tab_index)
    }


def clear_snapshot_cache() -> None:
    _load_snapshot_cached.cache_clear()
