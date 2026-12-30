"""TDX Wave Watch ZIP/KMZ/KML 服務、解析與程序共用快取。"""
from __future__ import annotations

import gzip
import html
import io
import json
import math
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
import zlib
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from xml.etree import ElementTree as ET

API_URL_DEFAULT = "https://tdx.transportdata.tw/api/cwa/api/v1/MED/product/raster/analysis/Wave_Watch"
TOKEN_URL = "https://tdx.transportdata.tw/auth/realms/TDXConnect/protocol/openid-connect/token"
TOKEN_REFRESH_BUFFER_SECONDS = 60
FAILURE_RETRY_SECONDS = 300
STATION_FILE = Path(__file__).resolve().parents[1] / "data" / "processed" / "stations.geojson"
STATION_CODE = "46714D"
LIUQIU_NAME = "小琉球浮標"
COORDINATE_ROUNDING_TOLERANCE_DEG = 0.000051
MAX_RESPONSE_BYTES = 20 * 1024 * 1024
MAX_MEMBER_BYTES = 12 * 1024 * 1024
MAX_TOTAL_UNCOMPRESSED_BYTES = 24 * 1024 * 1024
MAX_ARCHIVE_MEMBERS = 100
MAX_COMPRESSION_RATIO = 500
SENSITIVE_KEYS = re.compile(r"(?:access_?token|refresh_?token|token|authorization|client_?secret|client_?id|api_?key)", re.I)


def _positive_int_env(name, default):
    try:
        value = int(os.environ.get(name, default))
        return value if value > 0 else default
    except (TypeError, ValueError):
        return default


# TDX 服務頁未公布本服務的更新頻率；3600 秒是專案設計值，不是官方更新承諾。
TTL_SECONDS = _positive_int_env("WAVE_WATCH_TTL_SECONDS", 3600)

_token_lock = threading.Lock()
_data_lock = threading.Lock()
_token_cache = {"value": None, "usable_until": 0.0, "expires_at": None}
_data_inflight = False
_cache = {
    "data": None,
    "cached_monotonic": 0.0,
    "last_attempt_monotonic": 0.0,
    "last_successful_fetch_at": None,
    "last_error": None,
}
_counts = {
    "api_attempts": 0,
    "api_request_attempts": 0,
    "api_http_responses": 0,
    "successful_parses": 0,
    "api_skipped": 0,
    "token_attempts": 0,
    "token_http_attempts": 0,
    "token_http_responses": 0,
    "token_cache_hits": 0,
}


def _local_name(tag):
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def _children(element, name):
    return [child for child in list(element) if _local_name(child.tag) == name]


def _first(element, name):
    return next(iter(_children(element, name)), None)


def _element_text(element):
    if element is None:
        return None
    value = "".join(element.itertext()).strip()
    return value or None


class _DescriptionText(HTMLParser):
    """只抽出 KML description 的文字，不載入或執行其 HTML 內容。"""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag.lower() in {"br", "p", "div", "li", "tr"}:
            self.parts.append("\n")

    def handle_data(self, data):
        self.parts.append(data)

    def text(self):
        lines = []
        for raw_line in "".join(self.parts).splitlines():
            line = re.sub(r"\s+", " ", html.unescape(raw_line)).strip()
            if line:
                lines.append(line)
        return lines


def parse_monitoring_description(description):
    """把來源 HTML 轉成純文字及可辨識值；不把 HTML 放入 UI。"""
    parser = _DescriptionText()
    parser.feed(description or "")
    parser.close()
    lines = parser.text()
    joined = "\n".join(lines)
    window = next((re.search(r"過去\s*\d+\s*小時", line).group(0)
                   for line in lines if re.search(r"過去\s*\d+\s*小時", line)), None)
    height = next((float(match.group(1)) for line in lines
                   if (match := re.search(r"最大示性浪高\s*([0-9]+(?:\.[0-9]+)?)\s*公尺", line))), None)
    period = next((float(match.group(1)) for line in lines
                   if (match := re.search(r"週期\s*([0-9]+(?:\.[0-9]+)?)\s*秒", line))), None)
    status = next((line for line in lines if "警戒" in line and "長浪標準" not in line), None)
    update = next((line for line in lines if "更新時間" in line), None)
    return {
        "description_text": joined or None,
        "monitoring_period_text": window,
        "maximum_significant_wave_height_m": height,
        "period_s": period,
        "raw_status_text": status,
        "raw_update_time": update,
    }


class KmlCoordinateError(ValueError):
    def __init__(self, reason, raw, path, placemark_name, geometry_type, field_count=None):
        super().__init__(reason)
        self.diagnostic = {
            "placemark_name": placemark_name or "未提供",
            "element_path": path,
            "coordinates_raw": raw if raw is not None else "",
            "coordinate_field_count": field_count,
            "coordinate_tuple_count": len((raw or "").split()),
            "geometry_type": geometry_type,
            "reason": reason,
        }


def parse_kml_coordinates(text, path="未提供", placemark_name=None, geometry_type="未提供"):
    raw = text or ""
    if not raw.strip():
        raise KmlCoordinateError("coordinates 為空或缺少", raw, path, placemark_name, geometry_type, 0)
    normalized = re.sub(r"\s*,\s*", ",", raw.strip())
    positions = []
    for coordinate in normalized.split():
        values = coordinate.split(",")
        if len(values) not in (2, 3):
            raise KmlCoordinateError(
                f"座標 tuple 欄位數為 {len(values)}；僅接受 lon,lat 或 lon,lat,alt",
                raw, path, placemark_name, geometry_type, len(values),
            )
        if not values[0].strip() or not values[1].strip():
            raise KmlCoordinateError("經度或緯度欄位為空", raw, path, placemark_name, geometry_type, len(values))
        try:
            lon, lat = float(values[0]), float(values[1])
            altitude = float(values[2]) if len(values) == 3 and values[2].strip() else None
        except ValueError as exc:
            raise KmlCoordinateError("座標欄位不是有效數值", raw, path, placemark_name, geometry_type, len(values)) from exc
        if not (math.isfinite(lon) and math.isfinite(lat) and -180 <= lon <= 180 and -90 <= lat <= 90):
            raise KmlCoordinateError(
                f"經緯度超出有限數值範圍（lon={lon}, lat={lat}；預期 lon [-180,180]、lat [-90,90]）",
                raw, path, placemark_name, geometry_type, len(values),
            )
        position = [lon, lat]
        if altitude is not None:
            if not math.isfinite(altitude):
                raise KmlCoordinateError("高度不是有限數值", raw, path, placemark_name, geometry_type, len(values))
            position.append(altitude)
        positions.append(position)
    return positions


def _element_paths(root):
    paths = {id(root): f"/{_local_name(root.tag)}[1]"}

    def visit(parent, parent_path):
        counts = {}
        for child in list(parent):
            name = _local_name(child.tag)
            counts[name] = counts.get(name, 0) + 1
            path = f"{parent_path}/{name}[{counts[name]}]"
            paths[id(child)] = path
            visit(child, path)

    visit(root, paths[id(root)])
    return paths


def _parse_geometry(element, paths, placemark_name):
    name = _local_name(element.tag)
    if name in {"Point", "LineString", "LinearRing"}:
        node = _first(element, "coordinates")
        raw = "".join(node.itertext()) if node is not None else ""
        path = paths.get(id(node), paths.get(id(element), "未提供")) if node is not None else paths.get(id(element), "未提供")
        positions = parse_kml_coordinates(raw, path, placemark_name, name)
        if name == "Point":
            if len(positions) != 1:
                raise KmlCoordinateError("Point 必須恰有一組座標", raw, path, placemark_name, name,
                                         len(raw.strip().split()[0].split(",")) if raw.strip() else 0)
            return {"type": "Point", "coordinates": positions[0]}
        return {"type": "LineString", "coordinates": positions}
    if name == "Polygon":
        rings = []
        for boundary_name in ("outerBoundaryIs", "innerBoundaryIs"):
            for boundary in _children(element, boundary_name):
                ring = _first(boundary, "LinearRing")
                if ring is not None:
                    rings.append(_parse_geometry(ring, paths, placemark_name)["coordinates"])
        if not rings:
            raise KmlCoordinateError("Polygon 沒有可解析的 LinearRing", "", paths.get(id(element), "未提供"), placemark_name, name, 0)
        return {"type": "Polygon", "coordinates": rings}
    if name == "MultiGeometry":
        geometries = [_parse_geometry(child, paths, placemark_name) for child in list(element)]
        geometries = [geometry for geometry in geometries if geometry is not None]
        if not geometries:
            raise KmlCoordinateError("MultiGeometry 沒有可解析幾何", "", paths.get(id(element), "未提供"), placemark_name, name, 0)
        if len(geometries) == 1:
            return geometries[0]
        return {"type": "GeometryCollection", "geometries": geometries}
    return None


def _extended_data(element):
    values = {}
    extended = _first(element, "ExtendedData")
    if extended is None:
        return values
    for node in extended.iter():
        name = _local_name(node.tag)
        key = node.attrib.get("name")
        if not key or SENSITIVE_KEYS.search(key):
            continue
        if name == "Data":
            value = _element_text(_first(node, "value"))
        elif name == "SimpleData":
            value = _element_text(node)
        else:
            continue
        if value is not None:
            values[key] = value
    return values


def _parse_placemark(element, paths, index):
    name = _element_text(_first(element, "name"))
    props = {}
    if name is not None:
        props["name"] = name
    description = _element_text(_first(element, "description"))
    if description is not None:
        props["description"] = description
    style = _element_text(_first(element, "styleUrl"))
    if style is not None:
        props["style_url"] = style
    props.update(_extended_data(element))
    geometries = []
    for child in list(element):
        geometry = _parse_geometry(child, paths, name)
        if geometry is not None:
            geometries.append(geometry)
    if not geometries:
        raise KmlCoordinateError("Placemark 沒有支援的有效幾何", "", paths.get(id(element), "未提供"), name, "未提供", 0)
    geometry = geometries[0] if len(geometries) == 1 else {"type": "GeometryCollection", "geometries": geometries}
    feature = {"type": "Feature", "properties": props, "geometry": geometry}
    if element.attrib.get("id"):
        feature["id"] = element.attrib["id"]
        props["kml_id"] = element.attrib["id"]
    return feature


def _parse_kml(raw, kml_file):
    if len(raw) > MAX_MEMBER_BYTES:
        raise ValueError("KML 超過大小限制")
    if re.search(rb"<!\s*(DOCTYPE|ENTITY)\b", raw, re.I):
        raise ValueError("拒絕含 DTD 或 ENTITY 的 KML")
    root = ET.fromstring(raw)
    if _local_name(root.tag).lower() != "kml":
        raise ValueError("XML 根元素不是 KML")
    paths = _element_paths(root)
    placemarks = [element for element in root.iter() if _local_name(element.tag) == "Placemark"]
    features, diagnostics = [], []
    metadata = {}
    for container in root.iter():
        if _local_name(container.tag) == "Document":
            name = _element_text(_first(container, "name"))
            if name:
                metadata["document_name"] = name
            metadata.update(_extended_data(container))
    for index, element in enumerate(placemarks, 1):
        try:
            features.append(_parse_placemark(element, paths, index))
        except KmlCoordinateError as exc:
            diagnostic = dict(exc.diagnostic)
            diagnostic["placemark_index"] = index
            diagnostic["kml_file"] = Path(kml_file).name
            diagnostics.append(diagnostic)
    return features, diagnostics, len(placemarks), metadata


def _safe_read_member(archive, info, total):
    if info.is_dir():
        return None, total
    if info.flag_bits & 1:
        raise ValueError("拒絕讀取加密 ZIP member")
    if info.file_size > MAX_MEMBER_BYTES:
        raise ValueError("ZIP member 超過解壓大小限制")
    total += info.file_size
    if total > MAX_TOTAL_UNCOMPRESSED_BYTES:
        raise ValueError("ZIP 累計解壓大小超過限制")
    if info.file_size and info.compress_size == 0:
        raise ValueError("ZIP member 壓縮大小無效")
    if info.compress_size and info.file_size / info.compress_size > MAX_COMPRESSION_RATIO:
        raise ValueError("ZIP member 壓縮比超過限制")
    with archive.open(info, "r") as handle:
        content = handle.read(MAX_MEMBER_BYTES + 1)
    if len(content) != info.file_size or len(content) > MAX_MEMBER_BYTES:
        raise ValueError("ZIP member 實際解壓大小不符或超過限制")
    return content, total


def _reject_credentials(raw, credentials):
    for credential in credentials:
        if credential and len(credential) >= 8 and credential.encode("utf-8") in raw:
            raise ValueError("回應內容疑似含憑證，拒絕解析")


def load_station_reference(path=STATION_FILE):
    """讀取已驗證的站表，只取 46714D；不把站碼寫回 TDX 原始屬性。"""
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    for feature in payload.get("features", []):
        props = feature.get("properties") or {}
        if str(props.get("station_code", "")).upper() == STATION_CODE:
            point = feature.get("geometry") or {}
            coordinates = point.get("coordinates") or [None, None]
            return {
                "station_code": STATION_CODE,
                "name": props.get("name"),
                "longitude": coordinates[0],
                "latitude": coordinates[1],
                "source": props.get("source"),
            }
    return None


def _haversine_m(lon1, lat1, lon2, lat2):
    radius = 6_371_000
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    value = math.sin(dlat / 2) ** 2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon / 2) ** 2
    return radius * 2 * math.asin(min(1, math.sqrt(value)))


def _match_liuqiu(features, station_reference=None):
    matches = []
    reference = station_reference if station_reference is not None else load_station_reference()
    for feature in features:
        props = feature.get("properties") or {}
        name = str(props.get("name") or "")
        if "小琉球" not in name and "liuqiu" not in name.casefold():
            continue
        coordinates = (feature.get("geometry") or {}).get("coordinates") or []
        if len(coordinates) < 2:
            continue
        match = {
            "feature": feature,
            "station_code": None,
            "station_code_source": None,
            "coordinate_match": None,
            "distance_to_cwa_m": None,
            "match_basis": "名稱比對；無法核對站表座標",
        }
        if reference and reference.get("longitude") is not None and reference.get("latitude") is not None:
            lon, lat = coordinates[:2]
            dlon = lon - float(reference["longitude"])
            dlat = lat - float(reference["latitude"])
            match["distance_to_cwa_m"] = _haversine_m(lon, lat, float(reference["longitude"]), float(reference["latitude"]))
            match["coordinate_delta_deg"] = {"longitude": dlon, "latitude": dlat}
            match["coordinate_match"] = abs(dlon) <= COORDINATE_ROUNDING_TOLERANCE_DEG and abs(dlat) <= COORDINATE_ROUNDING_TOLERANCE_DEG
            match["match_basis"] = "Placemark 名稱＋與 CWA 46714D 站表座標在四位小數捨入誤差內相符" if match["coordinate_match"] else "Placemark 名稱相符；座標未落在四位小數捨入容差內"
            if match["coordinate_match"]:
                match["station_code"] = reference["station_code"]
                match["station_code_source"] = reference.get("source")
        matches.append(match)
    return matches


def validate_feature_collection(payload):
    errors = []
    types = {}
    if not isinstance(payload, dict) or payload.get("type") != "FeatureCollection" or not isinstance(payload.get("features"), list):
        return False, types, ["根節點不是合法 FeatureCollection"]
    for index, feature in enumerate(payload["features"]):
        if not isinstance(feature, dict) or feature.get("type") != "Feature":
            errors.append(f"feature[{index}] 不是 Feature")
            continue
        geometry = feature.get("geometry")
        if geometry is None:
            errors.append(f"feature[{index}] geometry 為空")
            continue
        pending = [geometry]
        found = 0
        while pending:
            item = pending.pop()
            if not isinstance(item, dict) or item.get("type") not in {"Point", "MultiPoint", "LineString", "MultiLineString", "Polygon", "MultiPolygon", "GeometryCollection"}:
                errors.append(f"feature[{index}] geometry 結構無效")
                continue
            kind = item["type"]
            types[kind] = types.get(kind, 0) + 1
            if kind == "GeometryCollection":
                pending.extend(item.get("geometries") or [])
                continue
            def collect(value):
                nonlocal found
                if isinstance(value, list) and len(value) >= 2 and all(isinstance(v, (int, float)) for v in value[:2]):
                    lon, lat = value[:2]
                    found += 1
                    if not (math.isfinite(lon) and math.isfinite(lat) and -180 <= lon <= 180 and -90 <= lat <= 90):
                        errors.append(f"feature[{index}] 座標不符合 [經度,緯度] 範圍")
                elif isinstance(value, list):
                    for child in value:
                        collect(child)
            collect(item.get("coordinates"))
        if found == 0:
            errors.append(f"feature[{index}] 沒有有效座標")
    return not errors, types, errors


def parse_archive(raw, station_reference=None, credentials=()):
    """安全解析 ZIP→KMZ→KML，輸出 GeoJSON 與純文字監測摘要。"""
    if len(raw) > MAX_RESPONSE_BYTES:
        raise ValueError("Wave Watch ZIP 超過回應大小限制")
    _reject_credentials(raw, credentials)
    if not zipfile.is_zipfile(io.BytesIO(raw)):
        raise ValueError("Wave Watch 回應不是 ZIP")
    total = 0
    features, diagnostics, kml_files, metadata = [], [], [], []
    raw_count = 0
    with zipfile.ZipFile(io.BytesIO(raw)) as outer:
        outer_members = outer.infolist()
        if len(outer_members) > MAX_ARCHIVE_MEMBERS:
            raise ValueError("外層 ZIP member 數量超過限制")
        for info in outer_members:
            suffix = Path(info.filename).suffix.casefold()
            if suffix not in {".kmz", ".kml"}:
                continue
            content, total = _safe_read_member(outer, info, total)
            if content is None:
                continue
            _reject_credentials(content, credentials)
            if suffix == ".kml":
                parsed_features, errors, count, document = _parse_kml(content, info.filename)
                features.extend(parsed_features)
                diagnostics.extend(errors)
                raw_count += count
                kml_files.append(info.filename)
                metadata.append(document)
                continue
            if not zipfile.is_zipfile(io.BytesIO(content)):
                raise ValueError(f"KMZ member 不是 ZIP：{Path(info.filename).name}")
            with zipfile.ZipFile(io.BytesIO(content)) as kmz:
                members = kmz.infolist()
                if len(members) > MAX_ARCHIVE_MEMBERS:
                    raise ValueError("KMZ member 數量超過限制")
                for kml_info in members:
                    if Path(kml_info.filename).suffix.casefold() != ".kml":
                        continue
                    kml_bytes, total = _safe_read_member(kmz, kml_info, total)
                    if kml_bytes is None:
                        continue
                    _reject_credentials(kml_bytes, credentials)
                    kml_path = f"{Path(info.filename).name}/{Path(kml_info.filename).name}"
                    parsed_features, errors, count, document = _parse_kml(kml_bytes, kml_path)
                    features.extend(parsed_features)
                    diagnostics.extend(errors)
                    raw_count += count
                    kml_files.append(kml_path)
                    metadata.append(document)
    if not kml_files:
        raise ValueError("ZIP/KMZ 中找不到 KML")
    geojson = {
        "type": "FeatureCollection",
        "features": features,
        # 資料來源只記錄公開端點，不把可能含查詢參數的環境變數寫進資料。
        "source": API_URL_DEFAULT,
        "published_at": None,
        "kml_files": kml_files,
        "kml_metadata": metadata,
        "raw_placemark_count": raw_count,
        "successful_placemark_count": len(features),
        "failed_placemark_count": len(diagnostics),
        "parse_diagnostics": diagnostics,
    }
    valid, geometry_types, errors = validate_feature_collection(geojson)
    if not valid:
        raise ValueError("轉換後 GeoJSON 驗證失敗：" + "; ".join(errors[:3]))
    matched = _match_liuqiu(features, station_reference)
    liuqiu = None
    if matched:
        match = matched[0]
        feature = match["feature"]
        props = feature.get("properties") or {}
        description = parse_monitoring_description(props.get("description"))
        coordinates = feature["geometry"]["coordinates"]
        liuqiu = {
            "name": props.get("name"),
            "station_code": match["station_code"],
            "station_code_source": match["station_code_source"],
            "station_code_is_original_tdx_property": False,
            "match_basis": match["match_basis"],
            "coordinate_match": match["coordinate_match"],
            "distance_to_cwa_m": match["distance_to_cwa_m"],
            "coordinate_delta_deg": match.get("coordinate_delta_deg"),
            "longitude": coordinates[0],
            "latitude": coordinates[1],
            "altitude": coordinates[2] if len(coordinates) > 2 else None,
            "raw_properties": props,
            **description,
        }
    return {
        "geojson": geojson,
        "liuqiu_monitoring": liuqiu,
        "liuqiu_match_count": len(matched),
        "geometry_types": geometry_types,
        "source": geojson["source"],
    }


def _request_token():
    client_id = os.environ.get("TDX_CLIENT_ID")
    client_secret = os.environ.get("TDX_CLIENT_SECRET")
    if not client_id or not client_secret:
        raise RuntimeError("尚未設定 TDX_CLIENT_ID 或 TDX_CLIENT_SECRET")
    body = urllib.parse.urlencode({
        "grant_type": "client_credentials",
        "client_id": client_id,
        "client_secret": client_secret,
    }).encode("utf-8")
    request = urllib.request.Request(
        TOKEN_URL,
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
        method="POST",
    )
    _counts["token_http_attempts"] += 1
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            _counts["token_http_responses"] += 1
            if response.status != 200:
                raise RuntimeError(f"TDX Token HTTP {response.status}")
            if "json" not in response.headers.get("Content-Type", "").lower():
                raise RuntimeError("TDX Token 回應不是 JSON")
            payload = json.loads(response.read().decode("utf-8-sig"))
    except urllib.error.HTTPError as exc:
        _counts["token_http_responses"] += 1
        raise RuntimeError(f"TDX Token HTTP {exc.code}") from None
    token = payload.get("access_token") if isinstance(payload, dict) else None
    expires = payload.get("expires_in") if isinstance(payload, dict) else None
    try:
        expires = int(expires)
    except (TypeError, ValueError):
        expires = 0
    if not isinstance(token, str) or not token or expires <= 0:
        raise RuntimeError("TDX Token 回應缺少有效 token 或 expires_in")
    return token, expires


def get_access_token(fetcher=None):
    """程序共用 Token 快取；永不回傳到 UI，也不記錄 token 值。"""
    fetch = fetcher or _request_token
    with _token_lock:
        now = time.monotonic()
        if _token_cache["value"] and now < _token_cache["usable_until"]:
            _counts["token_cache_hits"] += 1
            return _token_cache["value"]
        _counts["token_attempts"] += 1
        token, expires_in = fetch()
        now = time.monotonic()
        buffer = min(TOKEN_REFRESH_BUFFER_SECONDS, max(1.0, expires_in * 0.1))
        usable_seconds = max(0.0, expires_in - buffer)
        _token_cache.update(
            value=token,
            usable_until=now + usable_seconds,
            expires_at=datetime.now(timezone.utc).timestamp() + expires_in,
        )
        return token


def _validate_api_url(url):
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != "https" or parsed.hostname != "tdx.transportdata.tw" or parsed.username or parsed.password or parsed.fragment:
        raise RuntimeError("TDX_WAVE_WATCH_URL 必須是 TDX 網域 HTTPS URL")
    return url


def decode_http_body(raw: bytes, content_encoding: str | None = None) -> bytes:
    """解碼 Wave Watch HTTP body；已是 ZIP 時不重複解壓縮。"""
    if not isinstance(raw, (bytes, bytearray)):
        raise TypeError("Wave Watch HTTP body 必須是 bytes")
    body = bytes(raw)
    if len(body) > MAX_RESPONSE_BYTES:
        raise RuntimeError("Wave Watch HTTP 回應超過大小限制")

    encoding = (content_encoding or "identity").strip().lower()
    if "," in encoding:
        raise RuntimeError("Wave Watch 暫不支援多層 HTTP Content-Encoding")
    zip_signatures = (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08")
    is_zip = body.startswith(zip_signatures)
    is_gzip = body.startswith(b"\x1f\x8b")

    # 有些 HTTP client 會先解 gzip，但仍保留原始 Content-Encoding header。
    # ZIP magic 表示 body 已可交給既有 ZIP parser，不能再次解壓。
    if is_zip:
        return body
    if encoding in {"gzip", "x-gzip"} or (encoding in {"", "identity"} and is_gzip):
        if not is_gzip:
            raise RuntimeError("Wave Watch 標示 gzip，但 body 不是 gzip 格式")
        try:
            with gzip.GzipFile(fileobj=io.BytesIO(body), mode="rb") as stream:
                decoded = stream.read(MAX_RESPONSE_BYTES + 1)
        except (OSError, EOFError, zlib.error) as exc:
            raise RuntimeError("Wave Watch HTTP gzip 解碼失敗") from exc
        if len(decoded) > MAX_RESPONSE_BYTES:
            raise RuntimeError("Wave Watch gzip 解壓後超過大小限制")
        if decoded.startswith(b"\x1f\x8b"):
            raise RuntimeError("Wave Watch 回應含多層 gzip；拒絕重複解壓")
        return decoded
    if encoding in {"", "identity"}:
        return body
    raise RuntimeError(f"不支援的 Wave Watch HTTP Content-Encoding：{encoding}")


def _request_archive(token):
    url = os.environ.get("TDX_WAVE_WATCH_URL")
    if not url:
        raise RuntimeError("尚未設定 TDX_WAVE_WATCH_URL")
    request = urllib.request.Request(
        _validate_api_url(url),
        headers={"Authorization": f"Bearer {token}", "Accept": "application/octet-stream", "Accept-Encoding": "gzip"},
        method="GET",
    )
    _counts["api_request_attempts"] += 1
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            _counts["api_http_responses"] += 1
            if response.status != 200:
                raise RuntimeError(f"Wave Watch HTTP {response.status}")
            raw = response.read(MAX_RESPONSE_BYTES + 1)
            if len(raw) > MAX_RESPONSE_BYTES:
                raise RuntimeError("Wave Watch 回應超過大小限制")
            return decode_http_body(raw, response.headers.get("Content-Encoding"))
    except urllib.error.HTTPError as exc:
        _counts["api_http_responses"] += 1
        raise RuntimeError(f"Wave Watch HTTP {exc.code}") from None


def _fetch_latest():
    url = os.environ.get("TDX_WAVE_WATCH_URL")
    if not url:
        raise RuntimeError("尚未設定 TDX_WAVE_WATCH_URL")
    _validate_api_url(url)
    token = get_access_token()
    raw = _request_archive(token)
    client_id = os.environ.get("TDX_CLIENT_ID", "")
    client_secret = os.environ.get("TDX_CLIENT_SECRET", "")
    return parse_archive(raw, credentials=(client_id, client_secret, token))


def _snapshot(stale, from_cache):
    return {
        "data": _cache["data"],
        "last_successful_fetch_at": _cache["last_successful_fetch_at"],
        "stale": stale,
        "from_cache": from_cache,
        "last_error": _cache["last_error"],
        "ttl_seconds": TTL_SECONDS,
        "counts": dict(_counts),
    }


def get_wave_watch_data(force_refresh=False, fetcher=None):
    """取得長浪資料共用快取；失敗時回傳最後有效資料並標示 stale。"""
    global _data_inflight
    fetch = fetcher or _fetch_latest
    attempts_at_entry = _counts["api_attempts"]
    joined_inflight = _data_inflight
    now = time.monotonic()
    if not force_refresh and _cache["data"] is not None and now - _cache["cached_monotonic"] < TTL_SECONDS:
        _counts["api_skipped"] += 1
        return _snapshot(False, True)
    if not force_refresh and _cache["last_error"] and now - _cache["last_attempt_monotonic"] < FAILURE_RETRY_SECONDS:
        _counts["api_skipped"] += 1
        return _snapshot(_cache["data"] is not None, True)
    with _data_lock:
        now = time.monotonic()
        # 一般請求與同時按下的手動更新都共享同一次在途請求。
        if joined_inflight or _counts["api_attempts"] > attempts_at_entry:
            return _snapshot(_cache["data"] is not None and _cache["last_error"] is not None, True)
        if not force_refresh and _cache["data"] is not None and now - _cache["cached_monotonic"] < TTL_SECONDS:
            _counts["api_skipped"] += 1
            return _snapshot(False, True)
        if not force_refresh and _cache["last_error"] and now - _cache["last_attempt_monotonic"] < FAILURE_RETRY_SECONDS:
            _counts["api_skipped"] += 1
            return _snapshot(_cache["data"] is not None, True)
        _counts["api_attempts"] += 1
        _cache["last_attempt_monotonic"] = time.monotonic()
        _data_inflight = True
        try:
            data = fetch()
            if not isinstance(data, dict) or not isinstance(data.get("geojson"), dict):
                raise ValueError("Wave Watch 解析結果結構無效")
            _counts["successful_parses"] += 1
            _cache.update(
                data=data,
                cached_monotonic=time.monotonic(),
                last_successful_fetch_at=datetime.now(timezone.utc).astimezone().isoformat(),
                last_error=None,
            )
            return _snapshot(False, False)
        except Exception as exc:
            # 不把例外 URL、HTTP header 或憑證內容放入 UI／日誌。
            message = str(exc) if isinstance(exc, RuntimeError) and str(exc).startswith("尚未設定") else type(exc).__name__
            _cache["last_error"] = message
            return _snapshot(_cache["data"] is not None, False)
        finally:
            _data_inflight = False


def cache_status():
    age = time.monotonic() - _cache["cached_monotonic"] if _cache["data"] is not None else None
    now_wall = datetime.now(timezone.utc).timestamp()
    token_remaining = max(0.0, _token_cache["expires_at"] - now_wall) if _token_cache["expires_at"] else None
    return {
        "has_data": _cache["data"] is not None,
        "age_seconds": age,
        "ttl_seconds": TTL_SECONDS,
        "expired": age is not None and age >= TTL_SECONDS,
        "last_successful_fetch_at": _cache["last_successful_fetch_at"],
        "last_error": _cache["last_error"],
        "token_remaining_seconds": token_remaining,
        "counts": dict(_counts),
    }


def reset_for_test():
    global _data_inflight
    with _token_lock, _data_lock:
        _data_inflight = False
        _token_cache.update(value=None, usable_until=0.0, expires_at=None)
        _cache.update(data=None, cached_monotonic=0.0, last_attempt_monotonic=0.0,
                      last_successful_fetch_at=None, last_error=None)
        for key in _counts:
            _counts[key] = 0
