"""靜態景點至小琉球浮標距離與環域分析。"""
from __future__ import annotations

import csv
import json
import math
from pathlib import Path

import geopandas as gpd
from pyproj import CRS
from shapely.geometry import LineString, Point, mapping, shape

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data" / "processed"
OUTPUT_DIR = DATA_DIR / "spatial_analysis"
SOURCE_CRS = "EPSG:4326"
ANALYSIS_CRS = "EPSG:3826"
TARGET_STATION_CODE = "46714D"
BUFFER_RADII_M = (1000, 2000, 3000)
BUFFER_QUAD_SEGS = 64
METHOD_TEXT = (
    "將 RFC 7946 GeoJSON 的 WGS84 經緯度點投影至 TWD97 / TM2 zone 121（EPSG:3826），"
    "在公尺座標中計算點至點直線距離、建立 Shapely 圓形近似 Buffer，並以 buffer.covers(point) 判定；"
    "covers 將邊界點視為環域內。"
)


def _load_geojson(source):
    if isinstance(source, (str, Path)):
        return json.loads(Path(source).read_text(encoding="utf-8"))
    if isinstance(source, dict):
        return source
    raise TypeError("GeoJSON source 必須是路徑或 FeatureCollection dict")


def _crs_from_geojson(payload):
    crs_member = payload.get("crs")
    if crs_member is None:
        # RFC 7946 GeoJSON 不用舊式 crs member；座標基準為 WGS 84 longitude/latitude。
        return SOURCE_CRS
    try:
        name = crs_member["properties"]["name"]
        parsed = CRS.from_user_input(name)
    except Exception as exc:
        raise ValueError("GeoJSON 的舊式 crs 欄位無法辨識") from exc
    if not parsed.equals(CRS.from_user_input(SOURCE_CRS)):
        raise ValueError(f"空間分析只接受 WGS84 GeoJSON，收到 {parsed.to_string()}")
    return SOURCE_CRS


def _point_gdf(payload, label):
    if payload.get("type") != "FeatureCollection" or not isinstance(payload.get("features"), list):
        raise ValueError(f"{label} 不是 GeoJSON FeatureCollection")
    crs = _crs_from_geojson(payload)
    rows = []
    geometries = []
    for index, feature in enumerate(payload["features"]):
        if feature.get("type") != "Feature" or (feature.get("geometry") or {}).get("type") != "Point":
            raise ValueError(f"{label} feature[{index}] 不是 Point")
        properties = dict(feature.get("properties") or {})
        coordinates = feature["geometry"].get("coordinates") or []
        if len(coordinates) < 2:
            raise ValueError(f"{label} feature[{index}] 缺少經緯度")
        longitude, latitude = coordinates[:2]
        if not (math.isfinite(longitude) and math.isfinite(latitude) and -180 <= longitude <= 180 and -90 <= latitude <= 90):
            raise ValueError(f"{label} feature[{index}] 座標不符合 [longitude, latitude] 範圍")
        property_lon = properties.get("longitude")
        property_lat = properties.get("latitude")
        if property_lon is not None and not math.isclose(float(property_lon), longitude, abs_tol=1e-9):
            raise ValueError(f"{label} feature[{index}] longitude 屬性與 geometry 不一致")
        if property_lat is not None and not math.isclose(float(property_lat), latitude, abs_tol=1e-9):
            raise ValueError(f"{label} feature[{index}] latitude 屬性與 geometry 不一致")
        rows.append({"source_id": feature.get("id"), **properties})
        geometries.append(shape(feature["geometry"]))
    return gpd.GeoDataFrame(rows, geometry=geometries, crs=crs)


def _json_scalar(value):
    if hasattr(value, "item"):
        value = value.item()
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def _geojson_feature_collection(records, crs=SOURCE_CRS):
    features = []
    for record in records:
        geometry = record["geometry"]
        props = {key: _json_scalar(value) for key, value in record["properties"].items()}
        features.append({"type": "Feature", "properties": props, "geometry": mapping(geometry)})
    return {"type": "FeatureCollection", "features": features}


def _exclusive_band(distance_m):
    if distance_m <= 1000:
        return "0–1 km（含 1 km 邊界）"
    if distance_m <= 2000:
        return ">1–2 km（含 2 km 邊界）"
    if distance_m <= 3000:
        return ">2–3 km（含 3 km 邊界）"
    return ">3 km"


def point_in_buffer(buffer_geometry, point_geometry):
    """使用 covers；Buffer 邊界上的景點也算位於環域內。"""
    return bool(buffer_geometry.covers(point_geometry))


def _build_summary(rows):
    values = [row["distance_m"] for row in rows]
    return {
        "attraction_count": len(rows),
        "minimum_distance_m": min(values) if values else None,
        "maximum_distance_m": max(values) if values else None,
        "mean_distance_m": sum(values) / len(values) if values else None,
        "within_1km_count": sum(row["within_1km"] for row in rows),
        "within_2km_count": sum(row["within_2km"] for row in rows),
        "within_3km_count": sum(row["within_3km"] for row in rows),
        "exclusive_band_counts": {
            band: sum(row["exclusive_band"] == band for row in rows)
            for band in ("0–1 km（含 1 km 邊界）", ">1–2 km（含 2 km 邊界）", ">2–3 km（含 3 km 邊界）", ">3 km")
        },
    }


def analyze_spatial_data(attractions_source=None, stations_source=None):
    """讀既有 GeoJSON，投影、量距、Buffer 與 membership；不呼叫任何 API。"""
    attractions_payload = _load_geojson(attractions_source or (DATA_DIR / "attractions.geojson"))
    stations_payload = _load_geojson(stations_source or (DATA_DIR / "stations.geojson"))
    attractions_wgs84 = _point_gdf(attractions_payload, "海岸景點")
    stations_wgs84 = _point_gdf(stations_payload, "測站")
    if len(attractions_wgs84) != 6:
        raise ValueError(f"預期六個既有景點，實際為 {len(attractions_wgs84)} 筆")
    buoys = stations_wgs84[stations_wgs84["station_code"].astype(str).str.upper() == TARGET_STATION_CODE]
    if len(buoys) != 1:
        raise ValueError(f"預期唯一測站 {TARGET_STATION_CODE}，實際為 {len(buoys)} 筆")

    attractions_projected = attractions_wgs84.to_crs(ANALYSIS_CRS)
    buoy_projected = buoys.to_crs(ANALYSIS_CRS).iloc[0]
    buoy_point = buoy_projected.geometry
    buffer_geometries = {radius: buoy_point.buffer(radius, quad_segs=BUFFER_QUAD_SEGS) for radius in BUFFER_RADII_M}

    rows = []
    line_records = []
    for (_, attraction), (_, attraction_projected) in zip(attractions_wgs84.iterrows(), attractions_projected.iterrows()):
        point = attraction_projected.geometry
        distance = float(point.distance(buoy_point))
        membership = {radius: point_in_buffer(buffer_geometries[radius], point) for radius in BUFFER_RADII_M}
        props = {key: _json_scalar(value) for key, value in attraction.items() if key != "geometry"}
        row = {
            "id": props.get("id"),
            "name": props.get("name"),
            "longitude": float(attraction.geometry.x),
            "latitude": float(attraction.geometry.y),
            "distance_m": distance,
            "distance_km": distance / 1000,
            "within_1km": membership[1000],
            "within_2km": membership[2000],
            "within_3km": membership[3000],
            "exclusive_band": _exclusive_band(distance),
            "category": props.get("category"),
            "source": props.get("source"),
        }
        rows.append(row)
        line_records.append({
            "geometry": LineString([point, buoy_point]),
            "properties": {
                "id": row["id"], "name": row["name"],
                "station_code": TARGET_STATION_CODE,
                "distance_m": round(distance, 3),
                "distance_km": round(distance / 1000, 6),
                "analysis_crs": ANALYSIS_CRS,
                "source": row["source"],
            },
        })
    rows.sort(key=lambda row: row["distance_m"])

    # 線與 Buffer 先以分析 CRS 建立，再一起轉回 RFC 7946 的 WGS84 經緯度。
    lines_gdf = gpd.GeoDataFrame(
        [record["properties"] for record in line_records],
        geometry=[record["geometry"] for record in line_records],
        crs=ANALYSIS_CRS,
    ).to_crs(SOURCE_CRS)
    lines_geojson = _geojson_feature_collection([
        {"geometry": row.geometry, "properties": {key: _json_scalar(row[key]) for key in lines_gdf.columns if key != "geometry"}}
        for _, row in lines_gdf.iterrows()
    ])

    buffers_projected = gpd.GeoDataFrame(
        [{"radius_m": radius, "radius_km": radius / 1000, "station_code": TARGET_STATION_CODE,
          "analysis_crs": ANALYSIS_CRS, "source": str(buoys.iloc[0].get("source"))}
         for radius in BUFFER_RADII_M],
        geometry=[buffer_geometries[radius] for radius in BUFFER_RADII_M],
        crs=ANALYSIS_CRS,
    ).to_crs(SOURCE_CRS)
    buffers_geojson = _geojson_feature_collection([
        {"geometry": row.geometry, "properties": {key: _json_scalar(row[key]) for key in buffers_projected.columns if key != "geometry"}}
        for _, row in buffers_projected.iterrows()
    ])
    source_crs = _crs_from_geojson(attractions_payload)
    station_source_crs = _crs_from_geojson(stations_payload)
    return {
        "source_crs": source_crs,
        "station_source_crs": station_source_crs,
        "analysis_crs": ANALYSIS_CRS,
        "station_code": TARGET_STATION_CODE,
        "station_name": buoys.iloc[0].get("name"),
        "station_longitude": float(buoys.iloc[0].geometry.x),
        "station_latitude": float(buoys.iloc[0].geometry.y),
        "buffer_radii_m": list(BUFFER_RADII_M),
        "buffer_quad_segs": BUFFER_QUAD_SEGS,
        "boundary_included": True,
        "method": METHOD_TEXT,
        "rows": rows,
        "summary": _build_summary(rows),
        "distance_lines": lines_geojson,
        "buffers": buffers_geojson,
        "source_urls": {
            "attractions": sorted({str(feature.get("properties", {}).get("source")) for feature in attractions_payload["features"]}),
            "station": str(buoys.iloc[0].get("source")),
        },
    }


def write_analysis_outputs(analysis, output_dir=OUTPUT_DIR):
    """寫入分析表與 WGS84 GeoJSON 圖層，不更動來源 GeoJSON。"""
    target = Path(output_dir)
    target.mkdir(parents=True, exist_ok=True)
    (target / "attraction_buoy_distance_lines.geojson").write_text(
        json.dumps(analysis["distance_lines"], ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    (target / "buoy_buffers_1_2_3km.geojson").write_text(
        json.dumps(analysis["buffers"], ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    with (target / "attraction_buoy_distances.csv").open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(analysis["rows"][0].keys()))
        writer.writeheader()
        writer.writerows(analysis["rows"])
    return target


if __name__ == "__main__":
    result = analyze_spatial_data()
    output = write_analysis_outputs(result)
    print(f"SOURCE_CRS={result['source_crs']}")
    print(f"ANALYSIS_CRS={result['analysis_crs']}")
    print(f"ATTRACTIONS={result['summary']['attraction_count']}")
    for row in result["rows"]:
        print(json.dumps(row, ensure_ascii=False, sort_keys=True))
    print("SUMMARY=" + json.dumps(result["summary"], ensure_ascii=False, sort_keys=True))
    print(f"OUTPUT_DIR={output.as_posix()}")
