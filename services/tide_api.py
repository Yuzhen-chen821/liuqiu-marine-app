"""中央氣象署琉球鄉潮汐預報與獨立每日共用快取。"""
from __future__ import annotations

import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

API_URL = "https://opendata.cwa.gov.tw/api/v1/rest/datastore/F-A0021-001"
LOCATION_ID = "10013220"
LOCATION_NAME = "屏東縣琉球鄉"
TIMEZONE = ZoneInfo("Asia/Taipei")
TTL_SECONDS = 86400
FAILURE_RETRY_SECONDS = 300
NULL_MARKERS = {"", "none", "null", "-", "--", "n/a", "na"}

_lock = threading.Lock()
_cache = {"data": None, "cached_monotonic": 0.0, "last_attempt_monotonic": 0.0,
          "last_successful_fetch_at": None, "last_error": None}
_counts = {"attempts": 0, "http_responses": 0, "successful_parses": 0, "skipped": 0}


def _get(mapping, *names, default=None):
    if not isinstance(mapping, dict):
        return default
    for name in names:
        if name in mapping:
            return mapping[name]
    return default


def _text(value):
    if value is None:
        return None
    text = str(value).strip()
    # 修復部分本機下載快照把 UTF-8 位元組誤用 Latin-1 解碼的字串。
    if any(ch in text for ch in ("ä", "å", "æ", "ç", "è", "é", "\x8f", "\x9d")):
        try:
            text = text.encode("latin-1").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            pass
    return text or None


def _number(value):
    if value is None or str(value).strip().lower() in NULL_MARKERS:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _items(value):
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _parse_time(value):
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=TIMEZONE)
        return dt.astimezone(TIMEZONE)
    except (TypeError, ValueError):
        return None


def parse_response(payload, location_id=LOCATION_ID):
    """解析 CWA 潮汐 JSON，僅保留指定琉球鄉 LocationId 的滿乾潮事件。"""
    if not isinstance(payload, dict):
        raise ValueError("API 回應不是 JSON object")
    success = _get(payload, "success", "Success")
    if not (success is True or (isinstance(success, str) and success.strip().lower() == "true")):
        raise ValueError("API success 欄位不是 true")
    records = _get(payload, "records", "Records", default={}) or {}
    forecasts = _items(_get(records, "TideForecasts", "tideForecasts", default=[]))
    if not forecasts:
        raise ValueError("TideForecasts 為空")

    locations = []
    for forecast in forecasts:
        locations.extend(_items(_get(forecast, "Location", "location")))
    location = next((item for item in locations
                     if str(_get(item, "LocationId", "locationId", default="")) == str(location_id)), None)
    if location is None:
        raise ValueError(f"找不到 LocationId={location_id}")

    periods = _get(location, "TimePeriods", "timePeriods", default={}) or {}
    daily = _items(_get(periods, "Daily", "daily", default=[]))
    events = []
    for day in daily:
        for item in _items(_get(day, "Time", "time", default=[])):
            dt = _parse_time(_get(item, "DateTime", "dateTime"))
            tide = _text(_get(item, "Tide", "tide"))
            if dt is None or tide not in {"滿潮", "乾潮"}:
                continue
            heights = _get(item, "TideHeights", "tideHeights", default={}) or {}
            events.append({
                "datetime": dt.isoformat(),
                "tide": tide,
                "height_cm": _number(_get(heights, "AboveLocalMSL", "aboveLocalMSL")),
                "date": _text(_get(day, "Date", "date")),
                "lunar_date": _text(_get(day, "LunarDate", "lunarDate")),
                "tide_range": _text(_get(day, "TideRange", "tideRange")),
            })
    events.sort(key=lambda event: event["datetime"])
    if not events:
        raise ValueError(f"LocationId={location_id} 沒有可解析的滿潮／乾潮事件")

    return {
        "location_id": str(location_id),
        "location_name": _text(_get(location, "LocationName", "locationName")) or LOCATION_NAME,
        "longitude": _number(_get(location, "Longitude", "longitude")),
        "latitude": _number(_get(location, "Latitude", "latitude")),
        "height_field": "AboveLocalMSL",
        "height_unit": "cm",
        "height_datum": "相對當地平均海平面",
        "events": events,
        "source": "中央氣象署 F-A0021-001",
    }


def upcoming_events(data, now=None, hours=48):
    """依 Asia/Taipei 現在時間計算下一次滿／乾潮與未來事件。"""
    now = (now or datetime.now(TIMEZONE)).astimezone(TIMEZONE)
    end = now + timedelta(hours=hours)
    future = []
    for event in (data or {}).get("events", []):
        dt = _parse_time(event.get("datetime"))
        if dt and dt > now:
            future.append((dt, event))
    future.sort(key=lambda pair: pair[0])
    within = [event for dt, event in future if dt <= end]
    return {
        "next_high": next((event for _, event in future if event["tide"] == "滿潮"), None),
        "next_low": next((event for _, event in future if event["tide"] == "乾潮"), None),
        "events_48h": within,
        "events_24h": [event for dt, event in future if dt <= now + timedelta(hours=24)],
    }


def _fetch_latest():
    key = os.getenv("CWA_API_KEY")
    if not key:
        raise RuntimeError("尚未設定 CWA_API_KEY")
    query = urllib.parse.urlencode({"Authorization": key, "LocationId": LOCATION_ID, "format": "JSON"})
    request = urllib.request.Request(f"{API_URL}?{query}", headers={"Accept": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            _counts["http_responses"] += 1
            if response.status != 200:
                raise RuntimeError(f"CWA tide API HTTP {response.status}")
            content_type = response.headers.get("Content-Type", "").lower()
            if "json" not in content_type:
                raise RuntimeError("CWA tide API Content-Type 非 JSON")
            payload = json.loads(response.read().decode("utf-8-sig"))
    except urllib.error.HTTPError:
        _counts["http_responses"] += 1
        raise
    return parse_response(payload)


def get_tide_data(force_refresh=False, fetcher=None):
    """取得全程序共用潮汐快取；API 失敗時保留最後有效資料。"""
    fetch = fetcher or _fetch_latest
    now = time.monotonic()
    if not force_refresh and _cache["data"] is not None and now - _cache["cached_monotonic"] < TTL_SECONDS:
        _counts["skipped"] += 1
        return _snapshot(False, True)
    if not force_refresh and _cache["last_error"] and now - _cache["last_attempt_monotonic"] < FAILURE_RETRY_SECONDS:
        _counts["skipped"] += 1
        return _snapshot(_cache["data"] is not None, True)
    with _lock:
        now = time.monotonic()
        if not force_refresh and _cache["data"] is not None and now - _cache["cached_monotonic"] < TTL_SECONDS:
            _counts["skipped"] += 1
            return _snapshot(False, True)
        if not force_refresh and _cache["last_error"] and now - _cache["last_attempt_monotonic"] < FAILURE_RETRY_SECONDS:
            _counts["skipped"] += 1
            return _snapshot(_cache["data"] is not None, True)
        _counts["attempts"] += 1
        _cache["last_attempt_monotonic"] = time.monotonic()
        try:
            data = fetch()
            _counts["successful_parses"] += 1
            _cache.update(data=data, cached_monotonic=time.monotonic(),
                          last_successful_fetch_at=datetime.now(TIMEZONE).isoformat(), last_error=None)
            return _snapshot(False, False)
        except Exception as exc:
            message = re.sub(r"(?i)(Authorization=)[^&\s]+", r"\1[redacted]", str(exc))
            if isinstance(exc, urllib.error.HTTPError):
                message = f"HTTP {exc.code}"
            _cache["last_error"] = f"{type(exc).__name__}: {message}"
            return _snapshot(_cache["data"] is not None, False)


def _snapshot(stale, from_cache):
    return {"data": _cache["data"], "last_successful_fetch_at": _cache["last_successful_fetch_at"],
            "stale": stale, "from_cache": from_cache, "last_error": _cache["last_error"],
            "counts": dict(_counts), "ttl_seconds": TTL_SECONDS}


def cache_status():
    age = time.monotonic() - _cache["cached_monotonic"] if _cache["data"] is not None else None
    return {"has_data": _cache["data"] is not None, "age_seconds": age, "ttl_seconds": TTL_SECONDS,
            "expired": age is not None and age >= TTL_SECONDS, "counts": dict(_counts),
            "last_successful_fetch_at": _cache["last_successful_fetch_at"], "last_error": _cache["last_error"]}


def reset_for_test():
    with _lock:
        _cache.update(data=None, cached_monotonic=0.0, last_attempt_monotonic=0.0,
                      last_successful_fetch_at=None, last_error=None)
        for key in _counts:
            _counts[key] = 0
