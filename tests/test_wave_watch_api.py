"""TDX Wave Watch 一次性安全連線檢查；未設定環境變數時不發送請求。"""

import argparse
import json
import gzip
import io
import os
import re
import sys
import tempfile
import unittest
import zipfile
from unittest import mock
from xml.etree import ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen
import zlib


ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = ROOT / "data" / "raw" / "marine"
PROCESSED_DIR = ROOT / "data" / "processed" / "marine"
TOKEN_URL = "https://tdx.transportdata.tw/auth/realms/TDXConnect/protocol/openid-connect/token"
SENSITIVE_KEYS = re.compile(r"(access_?token|refresh_?token|token|authorization|client_?secret|client_?id|api_?key)", re.I)
CODE_KEYS = {"stationid", "stationcode", "stationno", "stationnumber", "siteid"}
NAME_KEYS = {"stationname", "sitename", "locationname", "name"}
MAX_RESPONSE_BYTES = 20 * 1024 * 1024
MAX_MEMBER_BYTES = 12 * 1024 * 1024
MAX_TOTAL_UNCOMPRESSED_BYTES = 24 * 1024 * 1024
MAX_ARCHIVE_MEMBERS = 100
MAX_COMPRESSION_RATIO = 500
SOURCE_URL = "https://tdx.transportdata.tw/api/cwa/api/v1/MED/product/raster/analysis/Wave_Watch"


def local_name(tag):
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def child_elements(element, name):
    return [child for child in list(element) if local_name(child.tag) == name]


def first_child(element, name):
    return next(iter(child_elements(element, name)), None)


def element_text(element):
    if element is None:
        return None
    text = "".join(element.itertext()).strip()
    return text or None


def safe_read_member(archive, info, total_uncompressed):
    if info.is_dir():
        return None, total_uncompressed
    if info.flag_bits & 0x1:
        raise ValueError("拒絕讀取加密 ZIP member")
    if info.file_size > MAX_MEMBER_BYTES:
        raise ValueError("ZIP member 超過解壓縮大小限制")
    new_total = total_uncompressed + info.file_size
    if new_total > MAX_TOTAL_UNCOMPRESSED_BYTES:
        raise ValueError("ZIP 解壓縮總大小超過限制")
    if info.file_size and info.compress_size == 0:
        raise ValueError("ZIP member 壓縮大小無效")
    if info.compress_size and info.file_size / info.compress_size > MAX_COMPRESSION_RATIO:
        raise ValueError("ZIP member 壓縮比超過限制")
    with archive.open(info, "r") as member:
        content = member.read(MAX_MEMBER_BYTES + 1)
    if len(content) > MAX_MEMBER_BYTES or len(content) != info.file_size:
        raise ValueError("ZIP member 實際解壓大小不符或超過限制")
    return content, new_total


def validate_zip_security(raw, credentials=()):
    """不解壓到磁碟，先檢查 ZIP/KMZ 結構、大小與可能含有的憑證。"""
    if len(raw) > MAX_RESPONSE_BYTES:
        raise ValueError("外層 ZIP 超過回應大小限制")
    reject_embedded_credentials(raw, credentials, "外層 ZIP")
    if not zipfile.is_zipfile(io.BytesIO(raw)):
        raise ValueError("API bytes 不是 ZIP archive")
    total_uncompressed = 0
    names = []
    with zipfile.ZipFile(io.BytesIO(raw)) as outer:
        outer_infos = outer.infolist()
        if len(outer_infos) > MAX_ARCHIVE_MEMBERS:
            raise ValueError("外層 ZIP member 數量超過限制")
        for info in outer_infos:
            names.append(info.filename)
            suffix = Path(info.filename).suffix.casefold()
            if suffix not in {".kmz", ".kml"}:
                continue
            member, total_uncompressed = safe_read_member(outer, info, total_uncompressed)
            if member is None:
                continue
            reject_embedded_credentials(member, credentials, "ZIP member")
            if suffix == ".kml":
                continue
            if not zipfile.is_zipfile(io.BytesIO(member)):
                raise ValueError(f"KMZ member 不是有效 ZIP：{Path(info.filename).name}")
            with zipfile.ZipFile(io.BytesIO(member)) as kmz:
                kmz_infos = kmz.infolist()
                if len(kmz_infos) > MAX_ARCHIVE_MEMBERS:
                    raise ValueError("KMZ member 數量超過限制")
                for kml_info in kmz_infos:
                    if Path(kml_info.filename).suffix.casefold() != ".kml":
                        continue
                    kml_bytes, total_uncompressed = safe_read_member(kmz, kml_info, total_uncompressed)
                    if kml_bytes is not None:
                        reject_embedded_credentials(kml_bytes, credentials, "KML")
    return names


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
    positions = []
    # KML 的座標 tuple 以空白分隔；逗號兩側允許有格式空白，須先移除，
    # 例如「120.5086,26.3525, 0」是一組三維座標，不是兩組座標。
    normalized = re.sub(r"\s*,\s*", ",", raw.strip())
    for coordinate in normalized.split():
        values = coordinate.split(",")
        if len(values) not in (2, 3):
            raise KmlCoordinateError(
                f"座標 tuple 欄位數為 {len(values)}；KML 僅接受 lon,lat 或 lon,lat,alt",
                raw, path, placemark_name, geometry_type, len(values),
            )
        if not values[0].strip() or not values[1].strip():
            raise KmlCoordinateError(
                "經度或緯度欄位為空", raw, path, placemark_name, geometry_type, len(values)
            )
        try:
            lon, lat = float(values[0]), float(values[1])
            altitude = float(values[2]) if len(values) == 3 and values[2].strip() else None
        except ValueError as exc:
            raise KmlCoordinateError(
                "座標欄位不是有效數值", raw, path, placemark_name, geometry_type, len(values)
            ) from exc
        if not (-180 <= lon <= 180 and -90 <= lat <= 90):
            raise KmlCoordinateError(
                f"經緯度超出範圍（lon={lon}, lat={lat}；預期 lon [-180,180]、lat [-90,90]）",
                raw, path, placemark_name, geometry_type, len(values),
            )
        position = [lon, lat]
        if altitude is not None:
            position.append(altitude)
        positions.append(position)
    return positions


def parse_kml_geometry(element, paths, placemark_name):
    name = local_name(element.tag)
    coordinates_node = first_child(element, "coordinates")
    coordinate_text = "".join(coordinates_node.itertext()) if coordinates_node is not None else None
    coordinate_path = paths.get(id(coordinates_node), paths.get(id(element), "未提供")) if coordinates_node is not None else paths.get(id(element), "未提供")
    if name == "Point":
        positions = parse_kml_coordinates(coordinate_text, coordinate_path, placemark_name, name)
        if len(positions) == 1:
            return {"type": "Point", "coordinates": positions[0]}
        first_tuple_fields = len(coordinate_text.split()[0].split(",")) if coordinate_text and coordinate_text.split() else 0
        raise KmlCoordinateError("Point 必須恰有一組座標", coordinate_text, coordinate_path, placemark_name, name, first_tuple_fields)
    if name in {"LineString", "LinearRing"}:
        positions = parse_kml_coordinates(coordinate_text, coordinate_path, placemark_name, name)
        return {"type": "LineString", "coordinates": positions}
    if name == "Polygon":
        rings = []
        for boundary_name in ("outerBoundaryIs", "innerBoundaryIs"):
            for boundary in child_elements(element, boundary_name):
                ring = first_child(boundary, "LinearRing")
                if ring is None:
                    continue
                ring_geometry = parse_kml_geometry(ring, paths, placemark_name)
                rings.append(ring_geometry["coordinates"])
        if not rings:
            raise KmlCoordinateError("Polygon 沒有有效的 LinearRing 座標", "", paths.get(id(element), "未提供"), placemark_name, name, 0)
        return {"type": "Polygon", "coordinates": rings}
    if name == "MultiGeometry":
        geometries = []
        for child in list(element):
            geometry = parse_kml_geometry(child, paths, placemark_name)
            if geometry is not None:
                geometries.append(geometry)
        if len(geometries) == 1:
            return geometries[0]
        return {"type": "GeometryCollection", "geometries": geometries} if geometries else None
    return None


def extended_data_values(element):
    values = {}
    extended = first_child(element, "ExtendedData")
    if extended is None:
        return values
    for node in extended.iter():
        node_name = local_name(node.tag)
        key = node.attrib.get("name")
        if not key:
            continue
        if node_name == "Data":
            value = element_text(first_child(node, "value"))
        elif node_name == "SimpleData":
            value = element_text(node)
        else:
            continue
        if value is not None and not SENSITIVE_KEYS.match(key):
            values[key] = value
    return values


def parse_placemark(placemark, index, paths):
    props = {}
    name = element_text(first_child(placemark, "name"))
    description = element_text(first_child(placemark, "description"))
    if name is not None:
        props["name"] = name
    if description is not None:
        props["description"] = description
    style_url = element_text(first_child(placemark, "styleUrl"))
    if style_url is not None:
        props["style_url"] = style_url
    props.update(extended_data_values(placemark))

    timestamp = first_child(placemark, "TimeStamp")
    when = element_text(first_child(timestamp, "when")) if timestamp is not None else None
    if when:
        props["time_stamp"] = when
    time_span = first_child(placemark, "TimeSpan")
    if time_span is not None:
        begin = element_text(first_child(time_span, "begin"))
        end = element_text(first_child(time_span, "end"))
        if begin:
            props["time_begin"] = begin
        if end:
            props["time_end"] = end

    geometries = []
    for child in list(placemark):
        geometry = parse_kml_geometry(child, paths, name)
        if geometry is not None:
            geometries.append(geometry)
    if len(geometries) == 1:
        geometry = geometries[0]
    elif geometries:
        geometry = {"type": "GeometryCollection", "geometries": geometries}
    else:
        geometry = None
    feature = {"type": "Feature", "properties": props, "geometry": geometry}
    source_id = placemark.attrib.get("id")
    if source_id:
        feature["id"] = source_id
        props["kml_id"] = source_id
    return feature


def kml_element_paths(root):
    paths = {}

    def visit(element, parent_path):
        counts = {}
        for child in list(element):
            child_name = local_name(child.tag)
            counts[child_name] = counts.get(child_name, 0) + 1
            path = f"{parent_path}/{child_name}[{counts[child_name]}]"
            paths[id(child)] = path
            visit(child, path)

    root_name = local_name(root.tag)
    paths[id(root)] = f"/{root_name}[1]"
    visit(root, paths[id(root)])
    return paths


def parse_kml_bytes(raw):
    if len(raw) > MAX_MEMBER_BYTES:
        raise ValueError("KML 超過大小限制")
    if re.search(rb"<!\s*(DOCTYPE|ENTITY)\b", raw, re.I):
        raise ValueError("拒絕含 DTD 或 ENTITY 的 KML")
    root = ET.fromstring(raw)
    if local_name(root.tag) != "kml":
        raise ValueError("XML 根元素不是 KML")
    document_metadata = {}
    placemarks = []
    paths = kml_element_paths(root)
    for element in root.iter():
        element_name = local_name(element.tag)
        if element_name == "Placemark":
            placemarks.append(element)
        elif element_name in {"Document", "Folder"}:
            container_name = element_text(first_child(element, "name"))
            container_description = element_text(first_child(element, "description"))
            if container_name and "document_name" not in document_metadata:
                document_metadata["document_name"] = container_name
            if container_description and "document_description" not in document_metadata:
                document_metadata["document_description"] = container_description
            document_metadata.update(extended_data_values(element))
            timestamp = first_child(element, "TimeStamp")
            when = element_text(first_child(timestamp, "when")) if timestamp is not None else None
            if when:
                document_metadata.setdefault("time_stamp", when)

    features = []
    diagnostics = []
    for index, placemark in enumerate(placemarks, start=1):
        try:
            feature = parse_placemark(placemark, index, paths)
            if feature["geometry"] is None:
                raise KmlCoordinateError(
                    "Placemark 沒有受支援且含有效座標的幾何",
                    "", paths.get(id(placemark), "未提供"),
                    element_text(first_child(placemark, "name")), "未提供", 0,
                )
            features.append(feature)
        except KmlCoordinateError as exc:
            diagnostic = dict(exc.diagnostic)
            diagnostic["placemark_index"] = index
            diagnostics.append(diagnostic)
    published_at = None
    for key, value in document_metadata.items():
        if re.search(r"publish|issued|generated|updated|release", key, re.I):
            published_at = value
            break
    if published_at:
        document_metadata["published_at"] = published_at
    return {
        "features": features,
        "metadata": document_metadata,
        "published_at": published_at,
        "raw_placemark_count": len(placemarks),
        "successful_placemark_count": len(features),
        "failed_placemark_count": len(diagnostics),
        "parse_diagnostics": diagnostics,
    }


def reject_embedded_credentials(data, credentials, context):
    for credential in credentials:
        if credential and len(credential) >= 8 and credential.encode("utf-8") in data:
            raise ValueError(f"{context} 內容疑似含憑證；拒絕保存")


def parse_zip_kmz_kml(raw, credentials=()):
    validate_zip_security(raw, credentials)
    total_uncompressed = 0
    all_features = []
    metadata = []
    kml_paths = []
    parse_diagnostics = []
    raw_placemark_count = 0
    failed_placemark_count = 0
    with zipfile.ZipFile(io.BytesIO(raw)) as outer:
        outer_infos = outer.infolist()
        if len(outer_infos) > MAX_ARCHIVE_MEMBERS:
            raise ValueError("外層 ZIP member 數量超過限制")
        for info in outer_infos:
            suffix = Path(info.filename).suffix.casefold()
            if suffix not in {".kmz", ".kml"}:
                continue
            member_bytes, total_uncompressed = safe_read_member(outer, info, total_uncompressed)
            if member_bytes is None:
                continue
            reject_embedded_credentials(member_bytes, credentials, "ZIP member")
            if suffix == ".kml":
                parsed = parse_kml_bytes(member_bytes)
                all_features.extend(parsed["features"])
                metadata.append(parsed["metadata"])
                kml_paths.append(info.filename)
                parse_diagnostics.extend(parsed["parse_diagnostics"])
                raw_placemark_count += parsed["raw_placemark_count"]
                failed_placemark_count += parsed["failed_placemark_count"]
                continue

            if not zipfile.is_zipfile(io.BytesIO(member_bytes)):
                raise ValueError(f"KMZ member 不是有效 ZIP：{Path(info.filename).name}")
            with zipfile.ZipFile(io.BytesIO(member_bytes)) as kmz:
                kmz_infos = kmz.infolist()
                if len(kmz_infos) > MAX_ARCHIVE_MEMBERS:
                    raise ValueError("KMZ member 數量超過限制")
                for kml_info in kmz_infos:
                    if Path(kml_info.filename).suffix.casefold() != ".kml":
                        continue
                    kml_bytes, total_uncompressed = safe_read_member(kmz, kml_info, total_uncompressed)
                    if kml_bytes is None:
                        continue
                    reject_embedded_credentials(kml_bytes, credentials, "KML")
                    parsed = parse_kml_bytes(kml_bytes)
                    all_features.extend(parsed["features"])
                    metadata.append(parsed["metadata"])
                    kml_paths.append(f"{Path(info.filename).name}/{Path(kml_info.filename).name}")
                    for diagnostic in parsed["parse_diagnostics"]:
                        diagnostic["kml_file"] = f"{Path(info.filename).name}/{Path(kml_info.filename).name}"
                    parse_diagnostics.extend(parsed["parse_diagnostics"])
                    raw_placemark_count += parsed["raw_placemark_count"]
                    failed_placemark_count += parsed["failed_placemark_count"]

    if not kml_paths:
        raise ValueError("ZIP/KMZ 中找不到 KML；未載入 NetworkLink 或其他附件")
    published_at = next((item.get("published_at") for item in metadata if item.get("published_at")), None)
    geojson = {
        "type": "FeatureCollection",
        "features": all_features,
        "source": SOURCE_URL,
        "published_at": published_at,
        "kml_files": kml_paths,
        "kml_metadata": metadata,
        "raw_placemark_count": raw_placemark_count,
        "successful_placemark_count": len(all_features),
        "failed_placemark_count": failed_placemark_count,
        "parse_diagnostics": parse_diagnostics,
    }
    return geojson


def validate_data_url(url):
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname != "tdx.transportdata.tw":
        raise ValueError("TDX_WAVE_WATCH_URL 必須是 TDX 網域下的 HTTPS URL")
    if parts.username or parts.password or parts.fragment:
        raise ValueError("TDX_WAVE_WATCH_URL 不得包含帳密或 fragment")
    return url


def request_json(request, timeout=30):
    with urlopen(request, timeout=timeout) as response:
        body = response.read()
        headers = {str(key).casefold(): value for key, value in response.headers.items()}
        return response.status, headers, body


def get_access_token(client_id, client_secret):
    body = urlencode({
        "grant_type": "client_credentials",
        "client_id": client_id,
        "client_secret": client_secret,
    }).encode("utf-8")
    request = Request(
        TOKEN_URL,
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
        method="POST",
    )
    status, headers, raw = request_json(request)
    content_type = headers.get("content-type", "")
    print(f"TOKEN_HTTP_STATUS={status}")
    if status != 200 or "json" not in content_type.casefold():
        raise RuntimeError("Token 回應狀態或格式不符")
    token_payload = json.loads(raw)
    token = token_payload.get("access_token")
    expires_in = token_payload.get("expires_in")
    if not isinstance(token, str) or not token or not isinstance(expires_in, (int, float)):
        raise RuntimeError("Token 回應缺少 access_token 或有效期限")
    print(f"TOKEN_EXPIRES_IN_SECONDS={int(expires_in)}")
    expires_at = datetime.now(timezone.utc) + timedelta(seconds=int(expires_in))
    print(f"TOKEN_EXPIRES_AT_UTC={expires_at.isoformat(timespec='seconds')}")
    return token


def records_from_payload(payload):
    if isinstance(payload, list):
        return payload
    if not isinstance(payload, dict):
        raise ValueError("JSON 根節點不是 object 或 array")
    if payload.get("type") == "FeatureCollection" and isinstance(payload.get("features"), list):
        return payload["features"]
    for key in ("features", "Features", "value", "Value", "data", "Data", "records", "Records"):
        value = payload.get(key)
        if isinstance(value, list):
            return value
        if isinstance(value, dict):
            for nested_key in ("features", "Features", "value", "Value", "data", "Data", "records", "Records"):
                nested = value.get(nested_key)
                if isinstance(nested, list):
                    return nested
    return [payload]


def properties_of(record):
    if not isinstance(record, dict):
        return {}
    props = record.get("properties")
    return props if isinstance(props, dict) else record


def find_casefold(mapping, names):
    wanted = {name.casefold() for name in names}
    if not isinstance(mapping, dict):
        return None
    for key, value in mapping.items():
        if str(key).casefold() in wanted:
            return value
    for value in mapping.values():
        if isinstance(value, dict):
            found = find_casefold(value, wanted)
            if found is not None:
                return found
        elif isinstance(value, list):
            for item in value:
                if isinstance(item, dict):
                    found = find_casefold(item, wanted)
                    if found is not None:
                        return found
    return None


def station_match(record):
    properties = properties_of(record)
    code = find_casefold(properties, CODE_KEYS)
    name = find_casefold(properties, NAME_KEYS)
    exact_code = str(code).strip().upper() == "46714D" if code is not None else False
    liuqiu_name = "琉球" in str(name) or "liu-qiu" in str(name).casefold() or "liuqiu" in str(name).casefold()
    return exact_code or liuqiu_name


def location_value(record):
    if not isinstance(record, dict):
        return None
    geometry = record.get("geometry")
    if isinstance(geometry, dict):
        return {"type": geometry.get("type"), "coordinates": geometry.get("coordinates")}
    props = properties_of(record)
    return {
        "longitude": find_casefold(props, {"stationlongitude", "longitude", "lon", "lng"}),
        "latitude": find_casefold(props, {"stationlatitude", "latitude", "lat"}),
    }


def redact(value):
    if isinstance(value, dict):
        return {key: redact(item) for key, item in value.items() if not SENSITIVE_KEYS.match(str(key))}
    if isinstance(value, list):
        return [redact(item) for item in value]
    return value


def decode_http_body(raw, content_encoding):
    """依 HTTP Content-Encoding 解壓；保留預設 SSL 驗證，不執行資料內容。"""
    encodings = [part.strip().casefold() for part in (content_encoding or "").split(",") if part.strip()]
    body = raw
    for encoding in reversed(encodings):
        if encoding in ("identity", ""):
            continue
        if encoding in ("gzip", "x-gzip"):
            body = gzip.decompress(body)
        elif encoding == "deflate":
            try:
                body = zlib.decompress(body)
            except zlib.error:
                body = zlib.decompress(body, -zlib.MAX_WBITS)
        else:
            raise ValueError(f"不支援的 Content-Encoding：{encoding}")
    return body


def strict_json_loads(text):
    def reject_constant(value):
        raise ValueError(f"非標準 JSON 常數：{value}")
    return json.loads(text, parse_constant=reject_constant)


def inspect_payload(raw, content_type, content_encoding=""):
    """辨識 JSON/GeoJSON、HTML、壓縮檔或其他 bytes；只用 JSON parser，不執行內容。"""
    try:
        body = decode_http_body(raw, content_encoding)
    except (OSError, EOFError, ValueError, zlib.error) as exc:
        return {"kind": "INVALID_OR_UNSUPPORTED_ENCODING", "error": str(exc), "body": None, "payload": None}

    if zipfile.is_zipfile(io.BytesIO(body)):
        with zipfile.ZipFile(io.BytesIO(body)) as archive:
            names = archive.namelist()
            return {"kind": "ZIP_ARCHIVE", "body": body, "payload": None, "archive_names": names}

    if body.startswith(b"\x1f\x8b"):
        try:
            body = gzip.decompress(body)
        except (OSError, EOFError) as exc:
            return {"kind": "INVALID_GZIP", "error": str(exc), "body": None, "payload": None}

    if not body:
        return {"kind": "EMPTY", "body": body, "payload": None}
    if b"\x00" in body[:4096]:
        return {"kind": "BINARY", "body": body, "payload": None}
    try:
        text = body.decode("utf-8-sig", errors="strict")
    except UnicodeDecodeError:
        return {"kind": "BINARY", "body": body, "payload": None}

    stripped = text.lstrip()
    if stripped[:32].casefold().startswith(("<!doctype html", "<html")):
        return {"kind": "HTML", "body": body, "payload": None}
    if not stripped.startswith(("{", "[")):
        kind = "XML_OR_TEXT" if stripped.startswith("<") else "UTF8_TEXT"
        return {"kind": kind, "body": body, "payload": None}
    try:
        payload = strict_json_loads(text)
    except (json.JSONDecodeError, ValueError) as exc:
        return {"kind": "INVALID_JSON", "error": str(exc), "body": body, "payload": None}

    kind = "GEOJSON" if isinstance(payload, dict) and payload.get("type") in {"Feature", "FeatureCollection"} else "JSON"
    return {"kind": kind, "body": body, "payload": payload}


def validate_feature_collection(payload):
    if not isinstance(payload, dict) or payload.get("type") != "FeatureCollection":
        return False, [], {}, []
    features = payload.get("features")
    if not isinstance(features, list):
        return False, [], {}, []
    property_names = set()
    geometry_types = {}
    errors = []
    for index, feature in enumerate(features):
        if not isinstance(feature, dict) or feature.get("type") != "Feature":
            errors.append(f"feature[{index}] 不是 GeoJSON Feature")
            continue
        props = feature.get("properties")
        if isinstance(props, dict):
            property_names.update(str(key) for key in props)
        geometry = feature.get("geometry")
        if geometry is None:
            geometry_types["null"] = geometry_types.get("null", 0) + 1
            continue
        pending_geometries = [geometry]
        while pending_geometries:
            current = pending_geometries.pop()
            if not isinstance(current, dict) or not isinstance(current.get("type"), str):
                errors.append(f"feature[{index}] geometry 結構無效")
                continue
            geometry_type = current["type"]
            if geometry_type not in {"Point", "MultiPoint", "LineString", "MultiLineString", "Polygon", "MultiPolygon", "GeometryCollection"}:
                errors.append(f"feature[{index}] 不支援的 geometry type：{geometry_type}")
                continue
            geometry_types[geometry_type] = geometry_types.get(geometry_type, 0) + 1
            if geometry_type == "GeometryCollection":
                nested = current.get("geometries")
                if not isinstance(nested, list):
                    errors.append(f"feature[{index}] GeometryCollection 缺少 geometries 陣列")
                else:
                    pending_geometries.extend(nested)
                continue
            positions = []
            def collect_positions(value):
                if not isinstance(value, list):
                    return
                if len(value) >= 2 and all(isinstance(number, (int, float)) for number in value[:2]):
                    positions.append(value)
                    return
                for child in value:
                    collect_positions(child)
            collect_positions(current.get("coordinates"))
            if not positions:
                errors.append(f"feature[{index}] {geometry_type} 缺少有效座標位置")
                continue
            for position in positions:
                lon, lat = position[:2]
                if not (-180 <= lon <= 180 and -90 <= lat <= 90):
                    errors.append(f"feature[{index}] 座標不符合 [經度, 緯度] 範圍")
                    break
    return not errors, sorted(property_names), geometry_types, errors


class PayloadFormatTests(unittest.TestCase):
    """只驗證格式解析邏輯；測試夾具不是長浪實測資料。"""

    def test_utf8_bom_json_is_parsed_despite_octet_stream(self):
        result = inspect_payload(b"\xef\xbb\xbf{\"ok\":true}", "application/octet-stream")
        self.assertEqual(result["kind"], "JSON")
        self.assertTrue(result["payload"]["ok"])

    def test_html_and_arbitrary_binary_are_rejected(self):
        self.assertEqual(inspect_payload(b"<!doctype html><html></html>", "application/octet-stream")["kind"], "HTML")
        self.assertEqual(inspect_payload(b"\x00\x01\xffrandom", "application/octet-stream")["kind"], "BINARY")

    def test_gzip_encoded_geojson_is_parsed(self):
        data = b'{"type":"FeatureCollection","features":[]}'
        result = inspect_payload(gzip.compress(data), "application/octet-stream", "gzip")
        self.assertEqual(result["kind"], "GEOJSON")
        self.assertEqual(result["payload"]["features"], [])

    def test_deflate_and_zip_are_classified(self):
        import zlib
        compressed = inspect_payload(zlib.compress(b'{"ok":true}'), "application/octet-stream", "deflate")
        self.assertEqual(compressed["kind"], "JSON")
        archive_buffer = io.BytesIO()
        with zipfile.ZipFile(archive_buffer, "w") as archive:
            archive.writestr("payload.json", '{"ok":true}')
        archive_result = inspect_payload(archive_buffer.getvalue(), "application/octet-stream")
        self.assertEqual(archive_result["kind"], "ZIP_ARCHIVE")
        self.assertEqual(archive_result["archive_names"], ["payload.json"])


class KmlArchiveTests(unittest.TestCase):
    """僅測試 ZIP/KMZ/KML 解析器；夾具不代表真實長浪資料。"""

    def make_outer_zip(self, kml_bytes):
        kmz_buffer = io.BytesIO()
        with zipfile.ZipFile(kmz_buffer, "w", compression=zipfile.ZIP_DEFLATED) as kmz:
            kmz.writestr("doc.kml", kml_bytes)
            kmz.writestr("ignored.bin", b"not loaded")
        outer_buffer = io.BytesIO()
        with zipfile.ZipFile(outer_buffer, "w", compression=zipfile.ZIP_DEFLATED) as outer:
            outer.writestr("2026-12-25-wave.kmz", kmz_buffer.getvalue())
            outer.writestr("readme.txt", "ignored")
        return outer_buffer.getvalue()

    def test_zip_kmz_kml_placemarks_extended_data_and_geometries(self):
        kml = '''<?xml version="1.0" encoding="UTF-8"?>
        <kml xmlns="http://www.opengis.net/kml/2.2"><Document>
          <name>Wave Watch fixture</name>
          <ExtendedData><Data name="publishedAt"><value>2026-12-25T16:00:00+08:00</value></Data></ExtendedData>
          <Placemark id="fixture-46714D"><name>小琉球浮標</name><description>fixture only</description>
            <ExtendedData><Data name="StationID"><value>46714D</value></Data>
              <Data name="WarningStatus"><value>UNMAPPED_RAW_VALUE</value></Data>
              <Data name="MaximumWaveHeight"><value>2.1</value></Data>
              <Data name="StartTime"><value>2026-12-25T15:00:00+08:00</value></Data>
              <Data name="EndTime"><value>2026-12-25T16:00:00+08:00</value></Data></ExtendedData>
            <Point><coordinates>120.377770,22.316940,0</coordinates></Point>
          </Placemark>
          <Placemark><name>測試線</name><LineString><coordinates>120.3,22.3 120.4,22.4</coordinates></LineString></Placemark>
        </Document></kml>'''.encode("utf-8")
        result = parse_zip_kmz_kml(self.make_outer_zip(kml))
        self.assertEqual(len(result["features"]), 2)
        self.assertEqual(result["published_at"], "2026-12-25T16:00:00+08:00")
        self.assertEqual(result["features"][0]["geometry"]["coordinates"], [120.37777, 22.31694, 0.0])
        self.assertTrue(station_match(result["features"][0]))
        self.assertEqual(find_casefold(properties_of(result["features"][0]), {"warningstatus"}), "UNMAPPED_RAW_VALUE")
        valid, _, geometry_types, errors = validate_feature_collection(result)
        self.assertTrue(valid, errors)
        self.assertEqual(geometry_types, {"LineString": 1, "Point": 1})

    def test_kml_networklink_is_not_loaded(self):
        kml = b'''<kml xmlns="http://www.opengis.net/kml/2.2"><Document>
          <NetworkLink><Link><href>https://example.invalid/remote.kml</href></Link></NetworkLink>
          <Placemark><name>local only</name><Point><coordinates>120,22</coordinates></Point></Placemark>
        </Document></kml>'''
        result = parse_zip_kmz_kml(self.make_outer_zip(kml))
        self.assertEqual(len(result["features"]), 1)

    def test_kml_dtd_or_entity_is_rejected(self):
        kml = b'''<!DOCTYPE kml [<!ENTITY xxe SYSTEM "file:///not-read">]>
          <kml xmlns="http://www.opengis.net/kml/2.2"><Document/></kml>'''
        with self.assertRaisesRegex(ValueError, "DTD 或 ENTITY"):
            parse_kml_bytes(kml)

    def test_zip_size_limit_is_enforced(self):
        outer_buffer = io.BytesIO()
        with zipfile.ZipFile(outer_buffer, "w", compression=zipfile.ZIP_STORED) as outer:
            outer.writestr("too-large.kml", b"x" * (MAX_MEMBER_BYTES + 1))
        with self.assertRaisesRegex(ValueError, "member 超過解壓縮大小限制"):
            parse_zip_kmz_kml(outer_buffer.getvalue())

    def test_valid_two_and_three_dimensional_coordinates_and_empty_altitude(self):
        kml = '''<kml xmlns="http://www.opengis.net/kml/2.2"><Document>
          <Placemark><name>2D</name><Point><coordinates> 120.1,22.1 </coordinates></Point></Placemark>
          <Placemark><name>3D empty altitude</name><Point><coordinates>\n 120.2,22.2, \n</coordinates></Point></Placemark>
          <Placemark><name>Line</name><LineString><coordinates>\n 120.3,22.3,4\n 120.4,22.4,5 \n</coordinates></LineString></Placemark>
        </Document></kml>'''.encode("utf-8")
        result = parse_zip_kmz_kml(self.make_outer_zip(kml))
        self.assertEqual(result["raw_placemark_count"], 3)
        self.assertEqual(result["successful_placemark_count"], 3)
        self.assertEqual(result["failed_placemark_count"], 0)
        self.assertEqual(result["features"][0]["geometry"]["coordinates"], [120.1, 22.1])
        self.assertEqual(result["features"][1]["geometry"]["coordinates"], [120.2, 22.2])
        self.assertEqual(result["features"][2]["geometry"]["coordinates"][1], [120.4, 22.4, 5.0])

    def test_real_world_matsu_and_dongsha_coordinate_whitespace(self):
        matsu = parse_kml_coordinates("120.5086,26.3525, 0", placemark_name="馬祖浮標", geometry_type="Point")
        dongsha = parse_kml_coordinates("118.8515,21.0781, 0", placemark_name="東沙島浮標", geometry_type="Point")
        self.assertEqual(matsu, [[120.5086, 26.3525, 0.0]])
        self.assertEqual(dongsha, [[118.8515, 21.0781, 0.0]])

    def test_comma_whitespace_normalization_keeps_multiple_coordinate_groups(self):
        positions = parse_kml_coordinates("\n 120.5086,26.3525, 0\n 118.8515,21.0781, 0 \n")
        self.assertEqual(positions, [[120.5086, 26.3525, 0.0], [118.8515, 21.0781, 0.0]])

    def test_malformed_coordinates_keep_named_diagnostics_and_valid_features(self):
        kml = '''<kml xmlns="http://www.opengis.net/kml/2.2"><Document>
          <Placemark><name>bad tuple count</name><Point><coordinates>120,22,3,4</coordinates></Point></Placemark>
          <Placemark><name>empty coordinates</name><Point><coordinates>\n  </coordinates></Point></Placemark>
          <Placemark><name>bad inside MultiGeometry</name><MultiGeometry>
            <Point><coordinates>120,22</coordinates></Point>
            <LineString><coordinates>120,22 121,23,4,5</coordinates></LineString>
          </MultiGeometry></Placemark>
          <Placemark><name>valid remains</name><Point><coordinates>120.5,22.5</coordinates></Point></Placemark>
        </Document></kml>'''.encode("utf-8")
        result = parse_zip_kmz_kml(self.make_outer_zip(kml))
        self.assertEqual(result["raw_placemark_count"], 4)
        self.assertEqual(result["successful_placemark_count"], 1)
        self.assertEqual(result["failed_placemark_count"], 3)
        self.assertEqual(result["features"][0]["properties"]["name"], "valid remains")
        errors = result["parse_diagnostics"]
        self.assertEqual([item["placemark_name"] for item in errors], [
            "bad tuple count", "empty coordinates", "bad inside MultiGeometry"
        ])
        self.assertEqual(errors[0]["coordinates_raw"], "120,22,3,4")
        self.assertEqual(errors[0]["coordinate_field_count"], 4)
        self.assertIn("/Point[1]/coordinates[1]", errors[0]["element_path"])
        self.assertEqual(errors[1]["coordinate_field_count"], 0)
        self.assertEqual(errors[2]["geometry_type"], "LineString")
        self.assertEqual(errors[2]["coordinate_field_count"], 4)

    def test_offline_mode_does_not_require_credentials(self):
        self.assertEqual(validate_zip_security(self.make_outer_zip(
            b'<kml xmlns="http://www.opengis.net/kml/2.2"><Document/></kml>'
        )), ["2026-12-25-wave.kmz", "readme.txt"])

    def test_raw_zip_is_saved_before_malformed_kml_parse_failure(self):
        raw = self.make_outer_zip(b"<kml><Document><Placemark>")
        with tempfile.TemporaryDirectory() as temp_dir:
            temp_root = Path(temp_dir) / "project"
            temp_raw = temp_root / "data" / "raw" / "marine"
            temp_processed = temp_root / "data" / "processed" / "marine"
            with mock.patch(__name__ + ".ROOT", temp_root), \
                    mock.patch(__name__ + ".RAW_DIR", temp_raw), \
                    mock.patch(__name__ + ".PROCESSED_DIR", temp_processed):
                with self.assertRaises(FileExistsError):
                    existing = temp_raw / "reserved.zip"
                    temp_raw.mkdir(parents=True, exist_ok=True)
                    existing.write_bytes(b"keep")
                    save_without_overwrite(existing, b"overwrite attempt")
                result = parse_and_save_archive(raw, "fixture download")
            saved = list(temp_raw.glob("tdx_wave_watch_*.zip"))
            self.assertEqual(result, 1)
            self.assertEqual(len(saved), 1)
            self.assertEqual(saved[0].read_bytes(), raw)

    def test_feature_collection_properties_geometry_and_lon_lat_ranges(self):
        payload = {"type": "FeatureCollection", "features": [{
            "type": "Feature", "properties": {"StationID": "46714D", "WarningStatus": "unmapped"},
            "geometry": {"type": "Point", "coordinates": [120.37777, 22.31694]},
        }]}
        valid, names, geometry_types, errors = validate_feature_collection(payload)
        self.assertTrue(valid, errors)
        self.assertEqual(names, ["StationID", "WarningStatus"])
        self.assertEqual(geometry_types, {"Point": 1})
        invalid = json.loads(json.dumps(payload))
        invalid["features"][0]["geometry"]["coordinates"] = [22.31694, 120.37777]
        self.assertFalse(validate_feature_collection(invalid)[0])


def safe_print_record(record):
    props = properties_of(record)
    interesting = {
        "station_code": find_casefold(props, CODE_KEYS),
        "station_name": find_casefold(props, NAME_KEYS),
        "start_time": find_casefold(props, {"starttime", "observationtime", "datetime", "observedat"}),
        "end_time": find_casefold(props, {"endtime", "updatetime", "issuetime"}),
        "warning_status": find_casefold(props, {"warningstatus", "warning_status"}),
        "maximum_wave_height": find_casefold(props, {"maximumwaveheight", "maximum_wave_height"}),
        "location": location_value(record),
        "property_keys": sorted(str(key) for key in props),
        "description": props.get("description"),
    }
    print("LIUQIU_RECORD=" + json.dumps(interesting, ensure_ascii=False, default=str))


def unique_output_path(directory, stem, suffix):
    directory.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    candidate = directory / f"{stem}_{timestamp}{suffix}"
    counter = 1
    while candidate.exists():
        candidate = directory / f"{stem}_{timestamp}_{counter}{suffix}"
        counter += 1
    return candidate


def save_without_overwrite(path, data):
    with path.open("xb") as output:
        output.write(data)


def parse_and_save_archive(raw, archive_source, credentials=(), already_saved=False):
    validate_zip_security(raw, credentials)
    if already_saved:
        raw_path = Path(archive_source).resolve()
        print(f"RAW_ZIP_REUSED={raw_path}")
    else:
        raw_path = unique_output_path(RAW_DIR, "tdx_wave_watch", ".zip")
        save_without_overwrite(raw_path, raw)
        print(f"RAW_ZIP_SAVED={raw_path.relative_to(ROOT).as_posix()}")

    try:
        geojson = parse_zip_kmz_kml(raw, credentials=credentials)
    except (ValueError, zipfile.BadZipFile, ET.ParseError, OSError) as exc:
        print("KML_PARSE=FAILED")
        print(f"ARCHIVE_PARSE_ERROR={type(exc).__name__}: {exc}")
        print("RAW_ARCHIVE_RETAINED=True")
        return 1

    valid, property_names, geometry_types, errors = validate_feature_collection(geojson)
    print("KML_PARSE=PARTIAL" if geojson["failed_placemark_count"] else "KML_PARSE=OK")
    print(f"KML_FILES={json.dumps(geojson['kml_files'], ensure_ascii=False)}")
    print(f"RAW_PLACEMARK_COUNT={geojson['raw_placemark_count']}")
    print(f"SUCCESSFUL_PLACEMARK_COUNT={geojson['successful_placemark_count']}")
    print(f"FAILED_PLACEMARK_COUNT={geojson['failed_placemark_count']}")
    print(f"FEATURE_COLLECTION_VALID={valid}")
    print(f"FEATURE_COUNT={len(geojson['features'])}")
    print("PROPERTY_NAMES=" + json.dumps(property_names, ensure_ascii=False))
    print("GEOMETRY_TYPES=" + json.dumps(geometry_types, ensure_ascii=False, sort_keys=True))
    print("COORDINATE_ORDER=KML coordinates are parsed as [longitude, latitude, optional altitude]")
    print(f"KML_PUBLISHED_AT={geojson.get('published_at') or '未提供'}")
    print("KML_METADATA=" + json.dumps(redact(geojson.get("kml_metadata", [])), ensure_ascii=False))
    if geojson["parse_diagnostics"]:
        print("PARSE_DIAGNOSTICS=" + json.dumps(geojson["parse_diagnostics"], ensure_ascii=False))
    if errors:
        print("GEOJSON_ERRORS=" + json.dumps(errors, ensure_ascii=False))

    matches = [feature for feature in geojson["features"] if station_match(feature)]
    print(f"LIUQIU_MATCH_COUNT={len(matches)}")
    has_station_code = any(find_casefold(properties_of(row), CODE_KEYS) is not None for row in geojson["features"])
    if has_station_code:
        print(f"STATION_CODE_46714D_MATCH={any(str(find_casefold(properties_of(row), CODE_KEYS)).strip().upper() == '46714D' for row in matches)}")
    else:
        print("STATION_CODE_46714D_MATCH=NOT_PRESENT_IN_KML_PROPERTIES")
    for feature in matches:
        safe_print_record(feature)

    if valid:
        geojson_path = unique_output_path(PROCESSED_DIR, "tdx_wave_watch", ".geojson")
        save_without_overwrite(geojson_path, (json.dumps(redact(geojson), ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
        print(f"GEOJSON_SAVED={geojson_path.relative_to(ROOT).as_posix()}")
    return 0 if valid and not geojson["failed_placemark_count"] else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description="TDX Wave Watch 單次安全擷取或離線 ZIP 解析")
    parser.add_argument("--offline-zip", type=Path, help="直接解析本機 ZIP，不呼叫 TDX API")
    args = parser.parse_args(argv)
    if args.offline_zip:
        try:
            raw = args.offline_zip.read_bytes()
        except OSError as exc:
            print(f"OFFLINE_READ_ERROR={type(exc).__name__}: {exc}")
            return 2
        print("MODE=OFFLINE_ZIP")
        print("TOKEN_REQUEST_ATTEMPTS=0")
        print("API_REQUEST_ATTEMPTS=0")
        print(f"OFFLINE_FILE={args.offline_zip}")
        print(f"RESPONSE_BYTES={len(raw)}")
        return parse_and_save_archive(raw, args.offline_zip, already_saved=True)

    names = ("TDX_CLIENT_ID", "TDX_CLIENT_SECRET", "TDX_WAVE_WATCH_URL")
    missing = [name for name in names if not os.environ.get(name)]
    if missing:
        print("SKIPPED_MISSING_ENV=" + ",".join(missing))
        print("TOKEN_REQUEST_ATTEMPTS=0")
        print("API_REQUEST_ATTEMPTS=0")
        return 2

    try:
        url = validate_data_url(os.environ["TDX_WAVE_WATCH_URL"])
    except ValueError as exc:
        print(f"CONFIG_ERROR={exc}")
        return 2

    print("TOKEN_REQUEST_ATTEMPTS=1")
    try:
        token = get_access_token(os.environ["TDX_CLIENT_ID"], os.environ["TDX_CLIENT_SECRET"])
    except HTTPError as exc:
        print(f"TOKEN_HTTP_STATUS={exc.code}")
        return 1
    except (URLError, TimeoutError, OSError, RuntimeError, json.JSONDecodeError) as exc:
        print(f"TOKEN_REQUEST_ERROR={type(exc).__name__}")
        return 1

    request = Request(url, headers={"Authorization": f"Bearer {token}", "Accept": "application/geo+json, application/json"}, method="GET")
    print("API_REQUEST_ATTEMPTS=1")
    try:
        status, headers, raw = request_json(request)
    except HTTPError as exc:
        print(f"API_HTTP_STATUS={exc.code}")
        return 1
    except (URLError, TimeoutError, OSError) as exc:
        print(f"API_REQUEST_ERROR={type(exc).__name__}")
        return 1

    print(f"API_HTTP_STATUS={status}")
    content_type = headers.get("content-type", "")
    content_encoding = headers.get("content-encoding", "identity")
    content_disposition = headers.get("content-disposition", "未提供")
    print(f"CONTENT_TYPE={content_type}")
    print(f"CONTENT_DISPOSITION={content_disposition}")
    print(f"CONTENT_ENCODING={content_encoding}")
    print(f"API_DATE={headers.get('date', '未提供')}")
    print(f"API_LAST_MODIFIED={headers.get('last-modified', '未提供')}")
    print(f"RESPONSE_BYTES={len(raw)}")
    print(f"BODY_PREFIX_HEX={raw[:16].hex(' ')}")
    if status != 200:
        print("PAYLOAD_PARSE=SKIPPED_NON_200_STATUS")
        return 1
    inspected = inspect_payload(raw, content_type, content_encoding)
    print(f"PAYLOAD_KIND={inspected['kind']}")
    if inspected["kind"] == "ZIP_ARCHIVE":
        print(f"ARCHIVE_MEMBER_COUNT={len(inspected['archive_names'])}")
        print("ARCHIVE_MEMBERS=" + json.dumps(inspected["archive_names"], ensure_ascii=False))
        credentials = (os.environ["TDX_CLIENT_ID"], os.environ["TDX_CLIENT_SECRET"], token)
        try:
            validate_zip_security(inspected["body"], credentials)
        except (ValueError, zipfile.BadZipFile, OSError) as exc:
            print("ZIP_SECURITY_CHECK=FAILED")
            print(f"ZIP_SECURITY_ERROR={type(exc).__name__}: {exc}")
            return 1
        print("ZIP_SECURITY_CHECK=PASSED")
        return parse_and_save_archive(inspected["body"], "API response", credentials=credentials)
    if inspected["kind"] not in {"JSON", "GEOJSON"}:
        print("JSON_PARSE=FAILED_NON_JSON_PAYLOAD")
        if inspected.get("error"):
            print(f"PARSE_ERROR={inspected['error']}")
        return 1
    payload = inspected["payload"]

    records = records_from_payload(payload)
    matches = [record for record in records if station_match(record)]
    print("JSON_PARSE=OK")
    print(f"ROOT_TYPE={payload.get('type', type(payload).__name__) if isinstance(payload, dict) else type(payload).__name__}")
    print(f"ROOT_KEYS={','.join(sorted(payload.keys())) if isinstance(payload, dict) else 'array'}")
    print(f"FEATURE_OR_RECORD_COUNT={len(records)}")
    if inspected["kind"] == "GEOJSON":
        valid, property_names, geometry_types, errors = validate_feature_collection(payload)
        print(f"FEATURE_COLLECTION_VALID={valid}")
        print(f"FEATURE_COUNT={len(payload.get('features', [])) if isinstance(payload.get('features'), list) else 0}")
        print("PROPERTY_NAMES=" + json.dumps(property_names, ensure_ascii=False))
        print("GEOMETRY_TYPES=" + json.dumps(geometry_types, ensure_ascii=False, sort_keys=True))
        print("POINT_COORDINATE_ORDER=GeoJSON positions are [longitude, latitude] per RFC 7946")
        if errors:
            print("GEOJSON_ERRORS=" + json.dumps(errors, ensure_ascii=False))
        if not valid:
            return 1
    print(f"LIUQIU_MATCH_COUNT={len(matches)}")
    print(f"STATION_CODE_46714D_MATCH={any(str(find_casefold(properties_of(row), CODE_KEYS)).strip().upper() == '46714D' for row in matches)}")
    for record in matches:
        safe_print_record(record)

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    output = RAW_DIR / f"tdx_wave_watch_{timestamp}.json"
    output.write_text(json.dumps(redact(payload), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"SANITIZED_RAW_RESPONSE={output.relative_to(ROOT).as_posix()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
