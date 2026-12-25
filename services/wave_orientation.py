"""小琉球海岸朝向、CWA 波浪來向與探索性幾何阻隔分析。"""
from __future__ import annotations

import csv
import json
import math
from datetime import datetime, timezone
from pathlib import Path

from pyproj import Geod, Transformer
from shapely.geometry import LineString, Point, shape
from shapely.ops import transform


ROOT = Path(__file__).resolve().parents[1]
ORIENTATION_DIR = ROOT / "data" / "processed" / "coastal_orientation"
ORIENTATION_CSV = ORIENTATION_DIR / "coastal_orientation.csv"
LAND_GEOJSON = ORIENTATION_DIR / "liuqiu_town_boundary_proxy.geojson"
BOUNDARY_GEOJSON = ORIENTATION_DIR / "liuqiu_boundary_line_proxy.geojson"
SOURCE_CRS = "EPSG:4326"
ANALYSIS_CRS = "EPSG:3826"
SCALES_M = (50, 100, 200)
RAY_LENGTH_M = 5000.0
RAY_START_OFFSET_M = 5.0
BOUNDARY_TOLERANCE_M = 5.0
MIN_INTERIOR_CROSSING_M = 10.0
DISPLAY_NORMAL_LENGTH_M = 220.0
DISPLAY_WAVE_DIRECTION_LENGTH_M = 1200.0
ARROW_HEAD_LENGTH_M = 90.0
GEOD = Geod(ellps="GRS80")
TO_PROJECTED = Transformer.from_crs(SOURCE_CRS, ANALYSIS_CRS, always_xy=True)
TO_GEOGRAPHIC = Transformer.from_crs(ANALYSIS_CRS, SOURCE_CRS, always_xy=True)


def normalize_bearing(value):
    """驗證角度；0 與 360 等價，缺值或超出範圍回傳 None。"""
    if value is None or isinstance(value, bool):
        return None
    try:
        bearing = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(bearing) or not 0.0 <= bearing <= 360.0:
        return None
    return bearing % 360.0


def angular_difference_deg(first, second):
    """兩個真北順時針方位的最小夾角，範圍 0–180 度。"""
    a = normalize_bearing(first)
    b = normalize_bearing(second)
    if a is None or b is None:
        return None
    return abs((a - b + 180.0) % 360.0 - 180.0)


def load_static_orientation_data(csv_path=ORIENTATION_CSV, land_path=LAND_GEOJSON,
                                 boundary_path=BOUNDARY_GEOJSON):
    """載入 V3.2 靜態成果；不讀取海象 API 或歷史快照波向。"""
    with Path(csv_path).open(encoding="utf-8-sig", newline="") as handle:
        csv_rows = list(csv.DictReader(handle))
    by_scale = {}
    for scale in SCALES_M:
        rows = [row for row in csv_rows if int(row["coast_sample_window_m"]) == scale]
        if len(rows) != 6:
            raise ValueError(f"取樣尺度 {scale} m 預期六筆景點，實際為 {len(rows)}")
        by_scale[scale] = rows
    land_payload = json.loads(Path(land_path).read_text(encoding="utf-8"))
    boundary_payload = json.loads(Path(boundary_path).read_text(encoding="utf-8"))
    if land_payload.get("type") != "FeatureCollection" or len(land_payload.get("features", [])) != 1:
        raise ValueError("琉球鄉面代理 GeoJSON 結構不符預期")
    if boundary_payload.get("type") != "FeatureCollection" or len(boundary_payload.get("features", [])) != 1:
        raise ValueError("琉球鄉邊界代理 GeoJSON 結構不符預期")
    land_geometry = shape(land_payload["features"][0]["geometry"])
    boundary_geometry = shape(boundary_payload["features"][0]["geometry"])
    if not land_geometry.is_valid or land_geometry.is_empty:
        raise ValueError("琉球鄉行政區面代理幾何無效")
    return {
        "rows_by_scale": by_scale,
        "land_geojson": land_payload,
        "boundary_geojson": boundary_payload,
        "land_projected": transform(TO_PROJECTED.transform, land_geometry),
        "source_crs": SOURCE_CRS,
        "analysis_crs": ANALYSIS_CRS,
        "proxy_year": "2019-06",
        "proxy_source": "內政部鄉鎮市區界 TOWN_MOI_1080617；行政區面外環代理，不是實測岸線",
    }


STATIC_ORIENTATION = load_static_orientation_data()


def _point_from_row(row):
    return Point(float(row["coast_proxy_lon"]), float(row["coast_proxy_lat"]))


def _bearing_endpoint(lon, lat, bearing, distance_m):
    normalized = normalize_bearing(bearing)
    if normalized is None:
        return None
    lon2, lat2, _ = GEOD.fwd(float(lon), float(lat), normalized, distance_m)
    return [lon2, lat2]


def _arrow_lines(lon, lat, bearing, length_m, head_length_m=ARROW_HEAD_LENGTH_M):
    """回傳主線與兩側箭頭翼，所有端點均由真實方位計算。"""
    tip = _bearing_endpoint(lon, lat, bearing, length_m)
    if tip is None:
        return None
    start = [float(lon), float(lat)]
    wing_a = _bearing_endpoint(tip[0], tip[1], bearing + 150.0, head_length_m)
    wing_b = _bearing_endpoint(tip[0], tip[1], bearing + 210.0, head_length_m)
    return [
        [start, tip],
        [tip, wing_a],
        [tip, wing_b],
    ]


def direction_feature_collection(longitude, latitude, bearing_deg, *, mode="observation"):
    """建立由浮標朝波浪來源方向的 GeoJSON 線；不是波浪傳播軌跡。"""
    bearing = normalize_bearing(bearing_deg)
    if bearing is None:
        return {"type": "FeatureCollection", "features": []}
    lines = _arrow_lines(longitude, latitude, bearing, DISPLAY_WAVE_DIRECTION_LENGTH_M)
    return {
        "type": "FeatureCollection",
        "name": "wave_from_direction",
        "features": [{
            "type": "Feature",
            "properties": {"layer": "wave_from_direction", "bearing_true_deg": bearing,
                           "mode": mode, "direction_definition": "波浪來向；由浮標指向波源方位"},
            "geometry": {"type": "MultiLineString", "coordinates": lines},
        }],
    }


def _blockage_for_row(row, wave_from_deg, land_projected=None):
    """以真北波源方位作 5 km 直線幾何檢查，不模擬波浪。"""
    if normalize_bearing(wave_from_deg) is None:
        return {"blocked": None, "interior_intersection_m": None, "reason": "波向缺值或無效"}
    land = land_projected if land_projected is not None else STATIC_ORIENTATION["land_projected"]
    land_core = land.buffer(-BOUNDARY_TOLERANCE_M)
    if land_core.is_empty:
        return {"blocked": None, "interior_intersection_m": None, "reason": "面內縮後無可用幾何"}

    point = _point_from_row(row)
    lon, lat = point.x, point.y
    # 射線從岸線沿「來向」前往假設波源；略過起點附近邊界接觸。
    start_lon, start_lat, _ = GEOD.fwd(lon, lat, normalize_bearing(wave_from_deg), RAY_START_OFFSET_M)
    end_lon, end_lat, _ = GEOD.fwd(lon, lat, normalize_bearing(wave_from_deg), RAY_LENGTH_M)
    start_x, start_y = TO_PROJECTED.transform(start_lon, start_lat)
    end_x, end_y = TO_PROJECTED.transform(end_lon, end_lat)
    ray = LineString([(start_x, start_y), (end_x, end_y)])
    blocked, interior_length = ray_intersects_land_interior(
        ray, land, tolerance_m=BOUNDARY_TOLERANCE_M,
        minimum_crossing_m=MIN_INTERIOR_CROSSING_M,
    )
    return {
        "blocked": bool(blocked),
        "interior_intersection_m": interior_length,
        "reason": "射線與內縮後陸地面內部相交" if blocked else "未超過內部相交長度門檻",
    }


def ray_intersects_land_interior(ray, land_projected, *, tolerance_m=BOUNDARY_TOLERANCE_M,
                                 minimum_crossing_m=MIN_INTERIOR_CROSSING_M):
    """忽略緩衝容差內的邊界帶，只在內部交長超過門檻時回報相交。"""
    land_core = land_projected.buffer(-float(tolerance_m))
    if land_core.is_empty:
        return None, None
    crossing = ray.intersection(land_core)
    interior_length = float(crossing.length) if not crossing.is_empty else 0.0
    return interior_length > float(minimum_crossing_m), interior_length


def analyze_wave_orientation(wave_from_deg, scale_m=100, *, land_projected=None):
    """計算六景點局部法線與來向夾角、排序及探索性幾何阻隔。"""
    if scale_m not in SCALES_M:
        raise ValueError(f"取樣尺度必須是 {SCALES_M} 之一")
    wave_from = normalize_bearing(wave_from_deg)
    records = []
    for row in STATIC_ORIENTATION["rows_by_scale"][scale_m]:
        normal = normalize_bearing(row.get("sea_normal_true_bearing_deg"))
        angle = angular_difference_deg(normal, wave_from)
        blockage = _blockage_for_row(row, wave_from, land_projected)
        records.append({
            "id": row["attraction_id"],
            "name": row["attraction_name"],
            "scale_m": scale_m,
            "distance_to_proxy_m": float(row["distance_to_admin_boundary_m"]),
            "within_admin_polygon": str(row["attraction_covered_by_admin_polygon"]).lower() == "true",
            "coast_proxy_lon": float(row["coast_proxy_lon"]),
            "coast_proxy_lat": float(row["coast_proxy_lat"]),
            "shore_tangent_grid_bearing_deg": normalize_bearing(row.get("shore_tangent_undirected_grid_deg")),
            "sea_normal_grid_bearing_deg": normalize_bearing(row.get("sea_normal_grid_bearing_deg")),
            "sea_normal_true_bearing_deg": normal,
            "wave_from_true_bearing_deg": wave_from,
            "angular_difference_deg": angle,
            "geometry_blocked": blockage["blocked"],
            "interior_intersection_m": blockage["interior_intersection_m"],
            "blockage_reason": blockage["reason"],
        })
    records.sort(key=lambda item: (item["angular_difference_deg"] is None,
                                   item["angular_difference_deg"] if item["angular_difference_deg"] is not None else math.inf,
                                   item["name"]))
    return {
        "scale_m": scale_m,
        "wave_from_true_bearing_deg": wave_from,
        "rows": records,
        "ray_length_m": RAY_LENGTH_M,
        "ray_start_offset_m": RAY_START_OFFSET_M,
        "boundary_tolerance_m": BOUNDARY_TOLERANCE_M,
        "minimum_interior_crossing_m": MIN_INTERIOR_CROSSING_M,
        "proxy_year": STATIC_ORIENTATION["proxy_year"],
        "proxy_source": STATIC_ORIENTATION["proxy_source"],
    }


def coastal_orientation_feature_collections(analysis):
    """依尺度產生最近岸點與向海法線圖層。"""
    points = []
    normals = []
    for row in analysis["rows"]:
        properties = {"id": row["id"], "name": row["name"],
                      "distance_to_proxy_m": row["distance_to_proxy_m"],
                      "normal_true_bearing_deg": row["sea_normal_true_bearing_deg"],
                      "scale_m": analysis["scale_m"]}
        points.append({"type": "Feature", "properties": properties,
                       "geometry": {"type": "Point", "coordinates": [row["coast_proxy_lon"], row["coast_proxy_lat"]]}})
        lines = _arrow_lines(row["coast_proxy_lon"], row["coast_proxy_lat"],
                             row["sea_normal_true_bearing_deg"], DISPLAY_NORMAL_LENGTH_M, 35.0)
        if lines is not None:
            normals.append({"type": "Feature", "properties": properties,
                            "geometry": {"type": "MultiLineString", "coordinates": lines}})
    return (
        {"type": "FeatureCollection", "name": "nearest_coast_proxy_points", "features": points},
        {"type": "FeatureCollection", "name": "sea_normal_arrows", "features": normals},
    )


def marine_snapshot_direction(snapshot, *, now=None, ttl_seconds=900):
    """從 Page 傳入的既有共用快取快照讀波向，不呼叫服務或更新 API。"""
    snapshot = snapshot or {}
    data = snapshot.get("data") or {}
    direction = normalize_bearing(data.get("wave_direction_deg"))
    if direction is None:
        return {"direction_deg": None, "observed_at": data.get("observed_at"),
                "status": "無有效波向資料", "stale": bool(snapshot.get("stale")),
                "last_successful_fetch_at": snapshot.get("last_successful_fetch_at"),
                "direction_text": data.get("wave_direction_text")}

    stale = bool(snapshot.get("stale"))
    last_success = snapshot.get("last_successful_fetch_at")
    if last_success:
        try:
            fetched_at = datetime.fromisoformat(str(last_success).replace("Z", "+00:00"))
            if fetched_at.tzinfo is None:
                fetched_at = fetched_at.replace(tzinfo=timezone.utc)
            current = now or datetime.now(timezone.utc)
            if current.tzinfo is None:
                current = current.replace(tzinfo=timezone.utc)
            stale = stale or (current - fetched_at).total_seconds() >= ttl_seconds
        except ValueError:
            stale = True
    return {
        "direction_deg": direction,
        "observed_at": data.get("observed_at"),
        "status": "快取過期，顯示最後有效觀測" if stale else "快取有效",
        "stale": stale,
        "last_successful_fetch_at": last_success,
        "direction_text": data.get("wave_direction_text"),
    }
