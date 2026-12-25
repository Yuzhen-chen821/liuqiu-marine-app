"""中央氣象署小琉球浮標 API 與程序共用 TTL 快取。"""
from __future__ import annotations

import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

API_URL = "https://opendata.cwa.gov.tw/api/v1/rest/datastore/O-B0075-001"
STATION_ID = "46714D"
TTL_SECONDS = 900
NULL_MARKERS = {"", "none", "null", "-", "--", "n/a", "na"}

_lock = threading.Lock()
_cache = {"data": None, "cached_monotonic": 0.0, "last_attempt_monotonic": 0.0,
          "last_successful_fetch_at": None, "last_error": None}
_counts = {"attempts": 0, "http_responses": 0, "successful_parses": 0, "skipped": 0}


def _is_success(value):
    return value is True or (isinstance(value, str) and value.strip().lower() == "true")


def _not_missing(value):
    return value is not None and str(value).strip().lower() not in NULL_MARKERS


def _number(value):
    if not _not_missing(value):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def parse_response(payload, station_id=STATION_ID):
    """驗證 API envelope 並選取測站最新觀測；不填補缺值。"""
    if not isinstance(payload, dict) or not _is_success(payload.get("Success", payload.get("success"))):
        raise ValueError("API Success 欄位不是 true")
    records = payload.get("Records", payload.get("records")) or {}
    sea = records.get("SeaSurfaceObs", records.get("seaSurfaceObs", {})) or {}
    locations = sea.get("Location", sea.get("location", [])) or []
    station = next((item for item in locations if str((item.get("Station") or item.get("station") or {}).get("StationID", (item.get("Station") or item.get("station") or {}).get("stationID", ""))) == station_id), None)
    if station is None:
        raise ValueError(f"找不到測站 {station_id}")
    times_obj = station.get("StationObsTimes", station.get("stationObsTimes", {})) or {}
    observations = times_obj.get("StationObsTime", times_obj.get("stationObsTime", [])) or []
    valid = []
    for item in observations:
        stamp = item.get("DateTime", item.get("dateTime"))
        if not stamp:
            continue
        try:
            dt = datetime.fromisoformat(stamp.replace("Z", "+00:00"))
        except (TypeError, ValueError):
            continue
        valid.append((dt, item))
    if not valid:
        raise ValueError(f"測站 {station_id} 沒有可解析的觀測時間")
    observed_at, latest = max(valid, key=lambda pair: pair[0])
    weather = latest.get("WeatherElements", latest.get("weatherElements", {})) or {}
    anemometer = weather.get("PrimaryAnemometer", weather.get("primaryAnemometer", {})) or {}
    return {
        "station_id": station_id,
        "observed_at": observed_at.isoformat(),
        "wave_height_m": _number(weather.get("WaveHeight", weather.get("waveHeight"))),
        "wave_period_s": _number(weather.get("WavePeriod", weather.get("wavePeriod"))),
        "wave_direction_deg": _number(weather.get("WaveDirection", weather.get("waveDirection"))),
        "wave_direction_text": (weather.get("WaveDirectionDescription", weather.get("waveDirectionDescription")) if _not_missing(weather.get("WaveDirectionDescription", weather.get("waveDirectionDescription"))) else None),
        "wind_speed_ms": _number(anemometer.get("WindSpeed", anemometer.get("windSpeed"))),
        "wind_direction_deg": _number(anemometer.get("WindDirection", anemometer.get("windDirection"))),
        "wind_direction_text": (anemometer.get("WindDirectionDescription", anemometer.get("windDirectionDescription")) if _not_missing(anemometer.get("WindDirectionDescription", anemometer.get("windDirectionDescription"))) else None),
        "sea_temperature_c": _number(weather.get("SeaTemperature", weather.get("seaTemperature"))),
        "source": "中央氣象署 O-B0075-001",
    }


def _request_latest():
    api_key = os.getenv("CWA_API_KEY")
    if not api_key:
        raise RuntimeError("尚未設定 CWA_API_KEY")
    query = urllib.parse.urlencode({"Authorization": api_key, "format": "JSON"})
    request = urllib.request.Request(f"{API_URL}?{query}", headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            _counts["http_responses"] += 1
            if response.status != 200:
                raise RuntimeError(f"CWA API HTTP {response.status}")
            content_type = response.headers.get("Content-Type", "").lower()
            if "json" not in content_type:
                raise RuntimeError(f"CWA API Content-Type 非 JSON：{content_type or '未提供'}")
            payload = json.loads(response.read().decode("utf-8-sig"))
    except urllib.error.HTTPError:
        _counts["http_responses"] += 1
        raise
    parsed = parse_response(payload)
    _counts["successful_parses"] += 1
    return parsed


def get_marine_data(force_refresh=False, fetcher=None):
    """取得共用快取；force_refresh 由手動更新觸發，鎖涵蓋整個請求。"""
    fetch = fetcher or _request_latest
    now = time.monotonic()
    if not force_refresh and _cache["data"] is not None and now - _cache["cached_monotonic"] < TTL_SECONDS:
        _counts["skipped"] += 1
        return _snapshot(stale=False, from_cache=True)
    if not force_refresh and _cache["last_error"] and now - _cache["last_attempt_monotonic"] < TTL_SECONDS:
        _counts["skipped"] += 1
        return _snapshot(stale=_cache["data"] is not None, from_cache=True)
    with _lock:
        now = time.monotonic()
        if not force_refresh and _cache["data"] is not None and now - _cache["cached_monotonic"] < TTL_SECONDS:
            _counts["skipped"] += 1
            return _snapshot(stale=False, from_cache=True)
        if not force_refresh and _cache["last_error"] and now - _cache["last_attempt_monotonic"] < TTL_SECONDS:
            _counts["skipped"] += 1
            return _snapshot(stale=_cache["data"] is not None, from_cache=True)
        _counts["attempts"] += 1
        _cache["last_attempt_monotonic"] = time.monotonic()
        try:
            data = fetch()
            _cache.update(data=data, cached_monotonic=time.monotonic(), last_successful_fetch_at=datetime.now(timezone.utc).astimezone().isoformat(), last_error=None)
            return _snapshot(stale=False, from_cache=False)
        except Exception as exc:
            # HTTP 用 URL 參數帶授權碼，任何錯誤訊息都先遮蔽該參數。
            message = re.sub(r"(?i)(Authorization=)[^&\s]+", r"\1[redacted]", str(exc))
            if isinstance(exc, urllib.error.HTTPError):
                message = f"HTTP {exc.code}"
            _cache["last_error"] = f"{type(exc).__name__}: {message}"
            return _snapshot(stale=_cache["data"] is not None, from_cache=False)


def _snapshot(stale, from_cache):
    return {"data": _cache["data"], "last_successful_fetch_at": _cache["last_successful_fetch_at"], "stale": stale,
            "from_cache": from_cache, "last_error": _cache["last_error"], "counts": dict(_counts)}


def cache_status():
    """回傳快取狀態及不含敏感資訊的呼叫計數。"""
    age = time.monotonic() - _cache["cached_monotonic"] if _cache["data"] is not None else None
    return {"has_data": _cache["data"] is not None, "age_seconds": age, "ttl_seconds": TTL_SECONDS,
            "expired": age is not None and age >= TTL_SECONDS, "last_successful_fetch_at": _cache["last_successful_fetch_at"],
            "last_error": _cache["last_error"], "counts": dict(_counts)}


def reset_for_test():
    """測試用：清空此程序模組快取與計數。"""
    with _lock:
        _cache.update(data=None, cached_monotonic=0.0, last_attempt_monotonic=0.0,
                      last_successful_fetch_at=None, last_error=None)
        for key in _counts:
            _counts[key] = 0
