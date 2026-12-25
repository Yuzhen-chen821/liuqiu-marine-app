"""以課程既有琉球鄉行政區面進行海岸朝向探索性分析。"""

from __future__ import annotations

import csv
import json
import math
from pathlib import Path

import geopandas as gpd
import matplotlib.pyplot as plt
from matplotlib import font_manager
from pyproj import Geod, Transformer
from shapely.geometry import LineString, Point, mapping
from shapely.ops import nearest_points


PROJECT_DIR = Path(__file__).resolve().parents[1]
COURSE_DIR = PROJECT_DIR.parent.parent / "115-1_GISprog"
TOWN_SHP = COURSE_DIR / "data" / "raw" / "Taiwan_boundaries" / "Town" / "Taiwan_town.shp"
ATTRACTIONS_PATH = PROJECT_DIR / "data" / "processed" / "attractions.geojson"
BUOY_SNAPSHOT_PATH = PROJECT_DIR / "data" / "raw" / "marine" / "cwa_buoy_observation.json"
OUTPUT_DIR = PROJECT_DIR / "data" / "processed" / "coastal_orientation"
REPORT_FIGURES_DIR = PROJECT_DIR / "reports" / "figures"

ANALYSIS_CRS = "EPSG:3826"
OUTPUT_CRS = "EPSG:4326"
SCALES_M = (50, 100, 200)
NORMAL_PROBE_M = 10.0
MAP_ARROW_LENGTH_M = 220.0
GEOMETRY_RAY_LENGTH_M = 5000.0


def configure_chinese_font() -> None:
    """優先使用 Windows 內建正黑體，避免圖中文字缺字。"""
    candidates = (
        Path(r"C:\Windows\Fonts\msjh.ttc"),
        Path(r"C:\Windows\Fonts\msjhl.ttc"),
    )
    for font_path in candidates:
        if font_path.exists():
            font_name = font_manager.FontProperties(fname=str(font_path)).get_name()
            plt.rcParams["font.family"] = font_name
            plt.rcParams["axes.unicode_minus"] = False
            return


def grid_bearing(dx: float, dy: float) -> float:
    """回傳以投影網格北為 0、順時針增加的方位角。"""
    return math.degrees(math.atan2(dx, dy)) % 360.0


def ring_point(line: LineString, distance: float) -> Point:
    """在線段環上依距離取點，支援越過閉合環起點。"""
    return line.interpolate(distance % line.length)


def local_tangent(line: LineString, station: float, window_m: float) -> tuple[Point, Point]:
    half = window_m / 2.0
    return ring_point(line, station - half), ring_point(line, station + half)


def outward_normal(
    land: object,
    center: Point,
    tangent_start: Point,
    tangent_end: Point,
) -> tuple[float, float, bool]:
    dx = tangent_end.x - tangent_start.x
    dy = tangent_end.y - tangent_start.y
    magnitude = math.hypot(dx, dy)
    if magnitude == 0:
        raise ValueError("局部海岸切線長度為零")

    # 兩個候選單位法線；以陸地面測試，選出指向陸地外的一側。
    nx, ny = -dy / magnitude, dx / magnitude
    plus_inside = land.contains(Point(center.x + nx * NORMAL_PROBE_M, center.y + ny * NORMAL_PROBE_M))
    minus_inside = land.contains(Point(center.x - nx * NORMAL_PROBE_M, center.y - ny * NORMAL_PROBE_M))
    ambiguous = plus_inside == minus_inside
    if plus_inside and not minus_inside:
        nx, ny = -nx, -ny
    elif ambiguous:
        # 退化情況不猜海陸：呼叫端保留 ambiguous 註記，方向不作正式判讀。
        nx, ny = float("nan"), float("nan")
    return nx, ny, ambiguous


def latest_saved_buoy_wave_direction() -> tuple[str | None, float | None]:
    """讀取既有快照中 46714D 最新可解析波向，不呼叫 API。"""
    if not BUOY_SNAPSHOT_PATH.exists():
        return None, None
    payload = json.loads(BUOY_SNAPSHOT_PATH.read_text(encoding="utf-8-sig"))
    root = payload.get("cwaopendata", payload)
    locations = root.get("Records", {}).get("SeaSurfaceObs", {}).get("Location", [])
    candidates: list[tuple[str, float]] = []
    for location in locations:
        station_id = str(location.get("Station", {}).get("StationID", ""))
        if station_id != "46714D":
            continue
        observations = location.get("StationObsTimes", {}).get("StationObsTime", [])
        for observation in observations:
            raw_direction = observation.get("WeatherElements", {}).get("WaveDirection")
            try:
                direction = float(raw_direction)
            except (TypeError, ValueError):
                continue
            if math.isfinite(direction) and 0.0 <= direction <= 360.0:
                candidates.append((str(observation.get("DateTime", "")), direction % 360.0))
    if not candidates:
        return None, None
    return max(candidates, key=lambda item: item[0])


def circular_difference_deg(a: float, b: float) -> float:
    return abs((a - b + 180.0) % 360.0 - 180.0)


def straight_source_ray_land_length(
    coastline_point: Point,
    source_bearing_true: float,
    to_geo: Transformer,
    geod: Geod,
    land: object,
) -> float:
    """量測 5 km 直線波源方位射線與陸地面的交長；不是波浪傳播模擬。"""
    lon1, lat1 = to_geo.transform(coastline_point.x, coastline_point.y)
    lon2, lat2, _ = geod.fwd(lon1, lat1, source_bearing_true, GEOMETRY_RAY_LENGTH_M)
    to_projected = Transformer.from_crs(OUTPUT_CRS, ANALYSIS_CRS, always_xy=True)
    x2, y2 = to_projected.transform(lon2, lat2)
    ray = LineString([coastline_point, Point(x2, y2)])
    return float(ray.intersection(land).length)


def main() -> None:
    configure_chinese_font()
    if not TOWN_SHP.exists():
        raise FileNotFoundError(f"找不到課程來源資料：{TOWN_SHP}")

    town_gdf = gpd.read_file(TOWN_SHP)
    target = town_gdf.loc[town_gdf["TOWNCODE"].astype(str) == "10013220"]
    if len(target) != 1:
        raise ValueError(f"琉球鄉行政區面筆數應為 1，實際為 {len(target)}")
    town_row = target.iloc[0]
    land = town_row.geometry
    if town_gdf.crs is None or town_gdf.crs.to_epsg() != 3826:
        raise ValueError(f"課程行政區資料 CRS 非 EPSG:3826：{town_gdf.crs}")
    if land is None or land.is_empty or not land.is_valid or land.geom_type not in {"Polygon", "MultiPolygon"}:
        raise ValueError("琉球鄉面幾何為空、無效或不是面幾何")

    # 行政區面外框只作海岸線代理；避免把其他島嶼行政邊界誤用為海岸。
    coastline = land.boundary
    if coastline.geom_type != "LineString" or not coastline.is_ring:
        raise ValueError(f"預期單一閉合外環，實際為 {coastline.geom_type}")

    attractions = gpd.read_file(ATTRACTIONS_PATH)
    if attractions.crs is None or attractions.crs.to_epsg() != 4326:
        raise ValueError(f"景點資料 CRS 非 EPSG:4326：{attractions.crs}")
    attractions_projected = attractions.to_crs(ANALYSIS_CRS)

    to_geo = Transformer.from_crs(ANALYSIS_CRS, OUTPUT_CRS, always_xy=True)
    geod = Geod(ellps="GRS80")
    buoy_time, buoy_wave_from_deg = latest_saved_buoy_wave_direction()
    records: list[dict[str, object]] = []
    normal_lines_100: list[tuple[str, LineString]] = []

    for _, attraction in attractions_projected.iterrows():
        point = attraction.geometry
        nearest_point = nearest_points(point, coastline)[1]
        station = coastline.project(nearest_point)
        base = {
            "attraction_id": str(attraction["id"]),
            "attraction_name": str(attraction["name"]),
            "attraction_lon": float(attractions.loc[attraction.name, "longitude"]),
            "attraction_lat": float(attractions.loc[attraction.name, "latitude"]),
            "coast_proxy_lon": to_geo.transform(nearest_point.x, nearest_point.y)[0],
            "coast_proxy_lat": to_geo.transform(nearest_point.x, nearest_point.y)[1],
            "distance_to_admin_boundary_m": point.distance(nearest_point),
            "attraction_covered_by_admin_polygon": bool(land.covers(point)),
        }

        for scale_m in SCALES_M:
            tangent_start, tangent_end = local_tangent(coastline, station, scale_m)
            tangent_dx = tangent_end.x - tangent_start.x
            tangent_dy = tangent_end.y - tangent_start.y
            tangent_grid = grid_bearing(tangent_dx, tangent_dy)
            tangent_undirected = tangent_grid % 180.0
            nx, ny, ambiguous = outward_normal(land, nearest_point, tangent_start, tangent_end)

            if ambiguous:
                sea_grid = sea_true = float("nan")
                normal_wave_angle = ray_land_m = float("nan")
                normal_line = None
            else:
                sea_grid = grid_bearing(nx, ny)
                dest_x = nearest_point.x + nx * 100.0
                dest_y = nearest_point.y + ny * 100.0
                lon1, lat1 = to_geo.transform(nearest_point.x, nearest_point.y)
                lon2, lat2 = to_geo.transform(dest_x, dest_y)
                sea_true = geod.inv(lon1, lat1, lon2, lat2)[0] % 360.0
                if buoy_wave_from_deg is None:
                    normal_wave_angle = ray_land_m = float("nan")
                else:
                    normal_wave_angle = circular_difference_deg(buoy_wave_from_deg, sea_true)
                    ray_land_m = straight_source_ray_land_length(
                        nearest_point, buoy_wave_from_deg, to_geo, geod, land
                    )
                normal_line = LineString(
                    [nearest_point, Point(nearest_point.x + nx * MAP_ARROW_LENGTH_M,
                                          nearest_point.y + ny * MAP_ARROW_LENGTH_M)]
                )
                if scale_m == 100:
                    normal_lines_100.append((str(attraction["name"]), normal_line))

            records.append(
                {
                    **base,
                    "coast_sample_window_m": scale_m,
                    "shore_tangent_grid_bearing_deg": tangent_grid,
                    "shore_tangent_undirected_grid_deg": tangent_undirected,
                    "sea_normal_grid_bearing_deg": sea_grid,
                    "sea_normal_true_bearing_deg": sea_true,
                    "buoy_snapshot_wave_from_deg": buoy_wave_from_deg,
                    "buoy_snapshot_observation_time": buoy_time,
                    "wave_from_vs_sea_normal_smallest_angle_deg": normal_wave_angle,
                    "straight_5km_source_ray_land_intersection_m": ray_land_m,
                    "normal_side_ambiguous": ambiguous,
                    "orientation_method": "local boundary tangent; choose exterior normal by polygon containment",
                }
            )

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    REPORT_FIGURES_DIR.mkdir(parents=True, exist_ok=True)

    csv_path = OUTPUT_DIR / "coastal_orientation.csv"
    with csv_path.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(records[0]))
        writer.writeheader()
        writer.writerows(records)

    land_geo = gpd.GeoDataFrame(
        [{"id": "liuqiu-town-10013220", "name": "琉球鄉行政區面（海岸代理）",
          "source": "課程 Taiwan_town.shp；內政部鄉鎮市區界 2019-06 版",
          "source_crs": ANALYSIS_CRS, "geometry_role": "administrative polygon, not surveyed shoreline"}],
        geometry=[land], crs=ANALYSIS_CRS,
    ).to_crs(OUTPUT_CRS)
    land_geo.to_file(OUTPUT_DIR / "liuqiu_town_boundary_proxy.geojson", driver="GeoJSON")

    coast_geo = gpd.GeoDataFrame(
        [{"id": "liuqiu-town-boundary-line", "name": "琉球鄉行政區外環（海岸代理線）",
          "source": "由 Taiwan_town.shp 琉球鄉 Polygon boundary 衍生",
          "geometry_role": "administrative boundary proxy; not an independently surveyed coastline"}],
        geometry=[coastline], crs=ANALYSIS_CRS,
    ).to_crs(OUTPUT_CRS)
    coast_geo.to_file(OUTPUT_DIR / "liuqiu_boundary_line_proxy.geojson", driver="GeoJSON")

    analysis_features: list[dict[str, object]] = []
    for _, row in attractions.iterrows():
        analysis_features.append(
            {"type": "Feature", "properties": {"layer": "attraction", "id": row["id"], "name": row["name"]},
             "geometry": mapping(row.geometry)}
        )
    for name, line in normal_lines_100:
        line_geo = gpd.GeoSeries([line], crs=ANALYSIS_CRS).to_crs(OUTPUT_CRS).iloc[0]
        analysis_features.append(
            {"type": "Feature", "properties": {"layer": "100m_window_sea_normal", "name": name,
                                                   "arrow_length_display_m": MAP_ARROW_LENGTH_M},
             "geometry": mapping(line_geo)}
        )
    analysis_fc = {"type": "FeatureCollection", "name": "liuqiu_coastal_orientation_analysis", "features": analysis_features}
    (OUTPUT_DIR / "coastal_orientation_analysis.geojson").write_text(
        json.dumps(analysis_fc, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    fig, ax = plt.subplots(figsize=(9, 9), constrained_layout=True)
    land_plot = land_geo.to_crs(ANALYSIS_CRS)
    coast_plot = coast_geo.to_crs(ANALYSIS_CRS)
    land_plot.plot(ax=ax, color="#dce9df", edgecolor="#526c55", linewidth=0.8, zorder=1)
    coast_plot.plot(ax=ax, color="#164e63", linewidth=1.2, zorder=2)
    attractions_projected.plot(ax=ax, color="#1769aa", markersize=28, zorder=4)
    for _, row in attractions_projected.iterrows():
        ax.annotate(str(row["name"]), (row.geometry.x, row.geometry.y), xytext=(4, 4),
                    textcoords="offset points", fontsize=8, zorder=5)
    for name, line in normal_lines_100:
        x0, y0 = line.coords[0]
        x1, y1 = line.coords[1]
        ax.annotate("", xy=(x1, y1), xytext=(x0, y0),
                    arrowprops={"arrowstyle": "->", "color": "#d55e00", "lw": 1.5}, zorder=3)
    ax.set_title("小琉球景點與海岸朝向（100 m 局部取樣；行政區界代理）")
    ax.set_xlabel("TWD97 TM2 東向座標（m）")
    ax.set_ylabel("TWD97 TM2 北向座標（m）")
    ax.set_aspect("equal")
    ax.grid(True, alpha=0.25)
    ax.text(0.02, 0.02, "橘箭頭：由行政區面辨識的向外法線；非浪向或安全指標。\n藍點：官方景點座標。海岸線為 2019 行政區面外環代理。",
            transform=ax.transAxes, fontsize=8, va="bottom",
            bbox={"facecolor": "white", "alpha": 0.8, "edgecolor": "none"})
    fig.savefig(REPORT_FIGURES_DIR / "v32_coastal_orientation.png", dpi=180)
    plt.close(fig)

    print(f"SOURCE={TOWN_SHP}")
    print(f"SOURCE_VERSION=內政部鄉鎮市區界 2019-06 (TOWN_MOI_1080617)")
    print(f"SOURCE_CRS={town_gdf.crs}; ANALYSIS_CRS={ANALYSIS_CRS}; OUTPUT_CRS={OUTPUT_CRS}")
    print(f"LIUQIU_GEOMETRY_VALID={land.is_valid}; TYPE={land.geom_type}; AREA_M2={land.area:.3f}; BOUNDARY_M={coastline.length:.3f}")
    print(f"ATTRACTIONS={len(attractions)}; SCALE_WINDOWS_M={SCALES_M}; RESULT_ROWS={len(records)}")
    print(f"SAVED_BUOY_WAVE_FROM_DEG={buoy_wave_from_deg}; OBSERVATION_TIME={buoy_time}; SOURCE=existing snapshot only")
    for record in records:
        print(
            "RESULT " + json.dumps(
                {key: record[key] for key in (
                    "attraction_name", "distance_to_admin_boundary_m", "attraction_covered_by_admin_polygon",
                    "coast_sample_window_m", "shore_tangent_undirected_grid_deg",
                    "sea_normal_grid_bearing_deg", "sea_normal_true_bearing_deg", "normal_side_ambiguous",
                    "buoy_snapshot_wave_from_deg", "buoy_snapshot_observation_time",
                    "wave_from_vs_sea_normal_smallest_angle_deg",
                    "straight_5km_source_ray_land_intersection_m",
                )}, ensure_ascii=False
            )
        )
    print(f"CSV={csv_path}")
    print(f"LAND_PROXY={OUTPUT_DIR / 'liuqiu_town_boundary_proxy.geojson'}")
    print(f"BOUNDARY_LINE_PROXY={OUTPUT_DIR / 'liuqiu_boundary_line_proxy.geojson'}")
    print(f"ANALYSIS_GEOJSON={OUTPUT_DIR / 'coastal_orientation_analysis.geojson'}")
    print(f"FIGURE={REPORT_FIGURES_DIR / 'v32_coastal_orientation.png'}")


if __name__ == "__main__":
    main()
