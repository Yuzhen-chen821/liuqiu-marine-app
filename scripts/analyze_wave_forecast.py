"""離線檢查 F-A0020-001 ZIP，輸出小琉球範圍表格與點位圖。"""

from __future__ import annotations

import csv
import math
import re
import zipfile
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from xml.etree import ElementTree as ET

import geopandas as gpd
import matplotlib.pyplot as plt
from matplotlib import font_manager
from pyproj import Transformer


ROOT = Path(__file__).resolve().parents[1]
ZIP_PATH = ROOT / "data" / "raw" / "wave_forecast" / "F-A0020-001.zip"
ATTRACTIONS_PATH = ROOT / "data" / "processed" / "attractions.geojson"
STATIONS_PATH = ROOT / "data" / "processed" / "stations.geojson"
OUTPUT_DIR = ROOT / "data" / "processed" / "wave_forecast"
BOUNDS = (120.30, 22.25, 120.45, 22.40)
XML_PATTERN = re.compile(
    r"(?P<run>\d{8})-(?P<variable>hs|t|dir)\.(?P<hour>\d{3})\.xml$"
)
NS = "urn:cwa:gov:tw:cwacommon:0.1"
NSMAP = {"c": NS}
VARIABLE_TAG = {"hs": "WaveHeight", "t": "WavePeriod", "dir": "WaveDirection"}


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def parse_number(value: str | None) -> float | None:
    if value is None or not value.strip():
        return None
    try:
        number = float(value)
    except ValueError:
        return None
    return number if math.isfinite(number) else None


def inspect_member(archive: zipfile.ZipFile, member: str, variable: str, keep_all: bool):
    """逐筆讀 XML Location，回傳 metadata、ROI 值與（需要時）完整格點。"""
    metadata: dict[str, str] = {}
    roi_values: dict[tuple[float, float], float | None] = {}
    all_values: dict[tuple[float, float], float | None] = {}
    value_tag = VARIABLE_TAG[variable]
    xmin, ymin, xmax, ymax = BOUNDS
    metadata_tags = {
        "DataDirection",
        "GridResolution",
        "GridDimensionX",
        "GridDimensionY",
        "InitialTime",
        "ForecastHour",
        "DateTime",
        "DatasetDescription",
        "LongitudeRange",
        "LatitudeRange",
    }

    with archive.open(member) as source:
        for _, element in ET.iterparse(source, events=("end",)):
            tag = local_name(element.tag)
            if tag == "Location":
                values = {local_name(child.tag): child.text for child in list(element)}
                lat = parse_number(values.get("Latitude"))
                lon = parse_number(values.get("Longitude"))
                if lat is not None and lon is not None:
                    key = (round(lon, 5), round(lat, 5))
                    value = parse_number(values.get(value_tag))
                    if keep_all:
                        all_values[key] = value
                    if xmin <= lon <= xmax and ymin <= lat <= ymax:
                        roi_values[key] = value
                element.clear()
            elif tag in metadata_tags and tag not in metadata:
                metadata[tag] = (element.text or "").strip()
    return metadata, roi_values, all_values


def write_csv(path: Path, fieldnames: list[str], rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def projected_xy(lon: float, lat: float) -> tuple[float, float]:
    # 檔案沒有宣告大地基準；此處把經緯度按 WGS84 作初步距離與繪圖假設。
    transformer = Transformer.from_crs("EPSG:4326", "EPSG:3826", always_xy=True)
    return transformer.transform(lon, lat)


def make_maps(grid_rows: list[dict], locations: list[dict]) -> None:
    font_path = font_manager.findfont("Microsoft JhengHei", fallback_to_default=True)
    plt.rcParams["font.family"] = font_manager.FontProperties(fname=font_path).get_name()
    plt.rcParams["axes.unicode_minus"] = False
    grid_xy = [projected_xy(float(row["longitude"]), float(row["latitude"])) for row in grid_rows]
    site_xy = [projected_xy(float(row["longitude"]), float(row["latitude"])) for row in locations]
    x_values = [point[0] / 1000 for point in grid_xy]
    y_values = [point[1] / 1000 for point in grid_xy]
    map_xlim = (min(x_values) - 2.5, max(x_values) + 2.5)
    map_ylim = (min(y_values) - 2.5, max(y_values) + 2.5)

    fig, ax = plt.subplots(figsize=(9, 7), constrained_layout=True)
    ax.scatter([p[0] / 1000 for p in grid_xy], [p[1] / 1000 for p in grid_xy],
               marker="s", s=110, color="#1f77b4", label="模式格點", zorder=2)
    ax.scatter([p[0] / 1000 for p in site_xy[:-1]], [p[1] / 1000 for p in site_xy[:-1]],
               marker="o", s=35, color="#164e8a", label="海岸景點", zorder=3)
    ax.scatter(site_xy[-1][0] / 1000, site_xy[-1][1] / 1000,
               marker="*", s=130, color="#f28e2b", label="CWA 浮標 46714D", zorder=4)
    for row, point in zip(locations, site_xy):
        ax.annotate(row["name"], (point[0] / 1000, point[1] / 1000),
                    xytext=(4, 4), textcoords="offset points", fontsize=8)
    for row, point in zip(grid_rows, grid_xy):
        ax.annotate(f"{row['longitude']:.1f}, {row['latitude']:.1f}",
                    (point[0] / 1000, point[1] / 1000), xytext=(4, -12),
                    textcoords="offset points", fontsize=8, color="#174a70")
    ax.set_title("F-A0020-001 小琉球研究範圍格點分布\n2026/12/25 08:00 臺灣時間；無插值")
    ax.set_xlabel("TWD97 TM2 東向座標（km；暫按 WGS84 解讀來源經緯度）")
    ax.set_ylabel("TWD97 TM2 北向座標（km；暫按 WGS84 解讀來源經緯度）")
    ax.set_xlim(*map_xlim)
    ax.set_ylim(*map_ylim)
    ax.grid(True, alpha=0.25)
    ax.legend(loc="best")
    fig.savefig(OUTPUT_DIR / "wave_grid_distribution_20261225_0800.png", dpi=180)
    plt.close(fig)

    heights = [float(row["wave_height_m"]) for row in grid_rows]
    fig, ax = plt.subplots(figsize=(9, 7), constrained_layout=True)
    scatter = ax.scatter([p[0] / 1000 for p in grid_xy], [p[1] / 1000 for p in grid_xy],
                         c=heights, cmap="viridis", s=480, marker="s",
                         edgecolors="black", linewidths=0.7, zorder=2)
    for row, point in zip(grid_rows, grid_xy):
        ax.annotate(f"{float(row['wave_height_m']):.2f} m",
                    (point[0] / 1000, point[1] / 1000), xytext=(0, 14),
                    textcoords="offset points", ha="center", va="bottom",
                    color="black", fontsize=8, fontweight="bold",
                    bbox={"boxstyle": "round,pad=0.2", "facecolor": "white", "alpha": 0.9})
    ax.scatter([p[0] / 1000 for p in site_xy[:-1]], [p[1] / 1000 for p in site_xy[:-1]],
               marker="o", s=30, color="#164e8a", label="海岸景點", zorder=3)
    ax.scatter(site_xy[-1][0] / 1000, site_xy[-1][1] / 1000,
               marker="*", s=110, color="#f28e2b", label="CWA 浮標 46714D", zorder=4)
    for row, point in zip(locations, site_xy):
        ax.annotate(row["name"], (point[0] / 1000, point[1] / 1000),
                    xytext=(4, 4), textcoords="offset points", fontsize=8)
    fig.colorbar(scatter, ax=ax, label="模式浪高（m）")
    ax.set_title("F-A0020-001 小琉球周邊浪高格點\n2026/12/25 08:00 臺灣時間；原始格點值、無插值")
    ax.set_xlabel("TWD97 TM2 東向座標（km；暫按 WGS84 解讀來源經緯度）")
    ax.set_ylabel("TWD97 TM2 北向座標（km；暫按 WGS84 解讀來源經緯度）")
    ax.set_xlim(*map_xlim)
    ax.set_ylim(*map_ylim)
    ax.grid(True, alpha=0.25)
    ax.legend(loc="best")
    fig.savefig(OUTPUT_DIR / "wave_height_grid_20261225_0800.png", dpi=180)
    plt.close(fig)


def main() -> None:
    if not ZIP_PATH.is_file():
        raise FileNotFoundError(ZIP_PATH)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    attractions = gpd.read_file(ATTRACTIONS_PATH)
    stations = gpd.read_file(STATIONS_PATH)
    attractions = attractions.to_crs("EPSG:4326") if attractions.crs else attractions.set_crs("EPSG:4326")
    stations = stations.to_crs("EPSG:4326") if stations.crs else stations.set_crs("EPSG:4326")
    locations = []
    for _, feature in attractions.iterrows():
        locations.append({"id": str(feature.get("id", "")), "name": str(feature["name"]),
                          "location_type": "海岸遊憩景點",
                          "longitude": float(feature.geometry.x), "latitude": float(feature.geometry.y)})
    buoy = stations[stations["station_code"].astype(str) == "46714D"]
    if len(attractions) != 6 or len(buoy) != 1:
        raise ValueError(f"預期 6 景點及 1 個 46714D；實際 {len(attractions)}、{len(buoy)}")
    buoy_row = buoy.iloc[0]
    locations.append({"id": "46714D", "name": str(buoy_row["name"]),
                      "location_type": "海象觀測浮標",
                      "longitude": float(buoy_row.geometry.x), "latitude": float(buoy_row.geometry.y)})

    with zipfile.ZipFile(ZIP_PATH) as archive:
        infos = archive.infolist()
        xml_members = {}
        for info in infos:
            match = XML_PATTERN.fullmatch(info.filename)
            if match:
                key = (match.group("variable"), int(match.group("hour")))
                if key in xml_members:
                    raise ValueError(f"重複 XML 成員：{info.filename}")
                xml_members[key] = info.filename
        expected = {(variable, hour) for variable in VARIABLE_TAG for hour in range(169)}
        if set(xml_members) != expected:
            raise ValueError(f"XML 成員集合與 3 變數 × 0–168 小時不一致：實際 {len(xml_members)}")

        values_by_variable: dict[str, dict[int, dict[tuple[float, float], float | None]]] = {
            variable: {} for variable in VARIABLE_TAG
        }
        metadata_samples = {}
        full_grid: dict[tuple[float, float], float | None] = {}
        coordinate_sets = {}
        full_values: dict[str, dict[tuple[float, float], float | None]] = {}
        all_roi_keys = None
        invalid_counts = {variable: 0 for variable in VARIABLE_TAG}
        present_counts = {variable: 0 for variable in VARIABLE_TAG}
        time_by_hour = {}
        initial_times = set()
        resolutions = set()
        dimensions = set()
        directions = set()

        for variable in VARIABLE_TAG:
            for hour in range(169):
                member = xml_members[(variable, hour)]
                metadata, roi, all_points = inspect_member(
                    archive, member, variable, keep_all=(hour == 0)
                )
                values_by_variable[variable][hour] = roi
                present_counts[variable] += len(roi)
                invalid_counts[variable] += sum(value is None for value in roi.values())
                if hour == 0:
                    coordinate_sets[variable] = set(all_points)
                    full_values[variable] = all_points
                    if variable == "hs":
                        full_grid = all_points
                    metadata_samples[variable] = metadata
                dt = datetime.fromisoformat(metadata["DateTime"])
                time_by_hour.setdefault(hour, set()).add(dt.isoformat())
                initial_times.add(metadata.get("InitialTime", ""))
                resolutions.add(metadata.get("GridResolution", ""))
                dimensions.add((metadata.get("GridDimensionX", ""), metadata.get("GridDimensionY", "")))
                directions.add(metadata.get("DataDirection", ""))

        roi_keys_by_var_hour = {
            (variable, hour): set(values)
            for variable in VARIABLE_TAG
            for hour, values in values_by_variable[variable].items()
        }
        all_roi_keys = set().union(*roi_keys_by_var_hour.values())
        if not all_roi_keys:
            raise ValueError("研究範圍沒有格點")

    sorted_times = [next(iter(time_by_hour[hour])) for hour in sorted(time_by_hour)]
    parsed_times = [datetime.fromisoformat(value) for value in sorted_times]
    time_steps = {(b - a).total_seconds() / 3600 for a, b in zip(parsed_times, parsed_times[1:])}
    if time_steps != {1.0}:
        raise ValueError(f"預報時刻不是連續逐小時：{time_steps}")
    forecast_hour0 = parsed_times[0]
    forecast_hour168 = parsed_times[-1]

    expected_local_coords = {
        (round(lon, 5), round(lat, 5))
        for lon in (120.3, 120.4)
        for lat in (22.3, 22.4)
    }
    actual_roi_coords = set(values_by_variable["hs"][0])
    if not actual_roi_coords.issubset(expected_local_coords):
        raise ValueError(f"研究範圍出現未預期座標：{actual_roi_coords - expected_local_coords}")
    missing_nominal = expected_local_coords - actual_roi_coords
    if missing_nominal:
        raise ValueError(f"研究範圍名義 0.1 度格點有未提供座標：{missing_nominal}")
    for variable in VARIABLE_TAG:
        if coordinate_sets[variable] != coordinate_sets["hs"]:
            raise ValueError(f"hour 0 全域格點座標集合與 hs 不同：{variable}")

    # 所有時次、所有變數都要有可轉換的值，才稱為該分析快照的有效格點。
    grid_rows = []
    for lon, lat in sorted(expected_local_coords):
        h = values_by_variable["hs"][0][(lon, lat)]
        period = values_by_variable["t"][0][(lon, lat)]
        direction = values_by_variable["dir"][0][(lon, lat)]
        if h is None or period is None or direction is None:
            raise ValueError(f"forecast hour 0 變數缺值：{lon},{lat}")
        grid_rows.append({
            "longitude": lon, "latitude": lat,
            "wave_height_m": h, "wave_period_s": period, "wave_direction_deg": direction,
            "forecast_time": forecast_hour0.isoformat(), "forecast_hour": 0,
            "grid_resolution_deg": next(iter(resolutions)),
            "source_crs_declared": "未在 XML metadata 指定",
            "distance_crs_assumption": "EPSG:4326/WGS84 經緯度假設",
        })

    hourly_rows = []
    for hour in range(169):
        forecast_time = datetime.fromisoformat(next(iter(time_by_hour[hour])))
        for lon, lat in sorted(expected_local_coords):
            hourly_rows.append({
                "longitude": lon, "latitude": lat,
                "forecast_hour": hour, "forecast_time": forecast_time.isoformat(),
                "wave_height_m": values_by_variable["hs"][hour][(lon, lat)],
                "wave_period_s": values_by_variable["t"][hour][(lon, lat)],
                "wave_direction_deg": values_by_variable["dir"][hour][(lon, lat)],
            })

    # 以 hour 0 三項數值皆為 finite 的全部原始點作最近鄰候選，不做插值。
    candidate_coords = []
    for key in coordinate_sets["hs"]:
        if all(full_values[var].get(key) is not None for var in VARIABLE_TAG):
            candidate_coords.append(key)
    transformer = Transformer.from_crs("EPSG:4326", "EPSG:3826", always_xy=True)
    candidate_xy = [transformer.transform(lon, lat) for lon, lat in candidate_coords]
    match_rows = []
    for location in locations:
        x, y = transformer.transform(location["longitude"], location["latitude"])
        index = min(range(len(candidate_xy)),
                    key=lambda idx: (candidate_xy[idx][0] - x) ** 2 + (candidate_xy[idx][1] - y) ** 2)
        lon, lat = candidate_coords[index]
        distance_m = math.hypot(candidate_xy[index][0] - x, candidate_xy[index][1] - y)
        if (lon, lat) not in expected_local_coords:
            raise ValueError(f"最近點落於初始研究範圍外，請核對格點：{location['name']} -> {lon},{lat}")
        match_rows.append({
            "source_id": location["id"], "name": location["name"],
            "location_type": location["location_type"],
            "source_longitude": location["longitude"], "source_latitude": location["latitude"],
            "grid_longitude": lon, "grid_latitude": lat,
            "distance_m": round(distance_m, 3), "distance_km": round(distance_m / 1000, 6),
            "grid_wave_height_m": values_by_variable["hs"][0][(lon, lat)],
            "grid_wave_period_s": values_by_variable["t"][0][(lon, lat)],
            "grid_wave_direction_deg": values_by_variable["dir"][0][(lon, lat)],
            "forecast_time": forecast_hour0.isoformat(),
            "method": "EPSG:3826 平面最近鄰；來源波浪 CRS 未明示，暫按 EPSG:4326 解讀",
        })

    grid_fields = list(grid_rows[0])
    write_csv(OUTPUT_DIR / "wave_grid_roi_hour_000.csv", grid_fields, grid_rows)
    write_csv(OUTPUT_DIR / "wave_grid_roi_hourly_169h.csv", list(hourly_rows[0]), hourly_rows)
    write_csv(OUTPUT_DIR / "nearest_valid_wave_grid_matches.csv", list(match_rows[0]), match_rows)

    map_locations = locations
    make_maps(grid_rows, map_locations)

    archive_bytes = ZIP_PATH.stat().st_size
    uncompressed_bytes = sum(info.file_size for info in zipfile.ZipFile(ZIP_PATH).infolist())
    shared_grid_counts = defaultdict(list)
    for row in match_rows:
        shared_grid_counts[(row["grid_longitude"], row["grid_latitude"])].append(row["name"])
    complete_roi_slots = len(expected_local_coords)
    valid_roi_coords = {
        coord for coord in expected_local_coords
        if all(values_by_variable[var][hour].get(coord) is not None
               for var in VARIABLE_TAG for hour in range(169))
    }
    complete_forecast_values = len(valid_roi_coords) == complete_roi_slots
    print(f"ZIP_BYTES={archive_bytes}")
    print(f"ZIP_UNCOMPRESSED_BYTES={uncompressed_bytes}")
    print(f"ZIP_MEMBER_COUNT={len(infos)}")
    print("ZIP_MEMBERS_BY_TYPE=XML hs:169 t:169 dir:169; CSV:3 (file.csv, manifest.csv, schema-file.csv)")
    print(f"XML_GRID_POINTS_PER_FILE={len(full_grid)}")
    print(f"UNIQUE_LATITUDE_COUNT={len({lat for _, lat in full_grid})}")
    print(f"UNIQUE_LONGITUDE_COUNT={len({lon for lon, _ in full_grid})}")
    print(f"XML_COORDINATE_SETS_EQUAL_AT_HOUR_0={len(set(map(frozenset, coordinate_sets.values()))) == 1}")
    print(f"DATASET_GRID_RESOLUTION={ascii(next(iter(resolutions)))}")
    print(f"DATASET_DIMENSION_X_Y={sorted(dimensions)}")
    print("DATA_DIRECTION=longitude west-to-east; latitude south-to-north (translated from XML metadata)")
    print(f"FIRST_VALID_TIME={forecast_hour0.isoformat()}")
    print(f"LAST_VALID_TIME={forecast_hour168.isoformat()}")
    print(f"TIME_STEP_HOURS={sorted(time_steps)}")
    print(f"ROI_BOUNDS={BOUNDS}")
    print(f"ROI_NOMINAL_GRID_COUNT={complete_roi_slots}")
    print(f"ROI_VALID_GRID_COUNT_ALL_VARIABLES_AND_169_HOURS={len(valid_roi_coords)}")
    print(f"ROI_INVALID_OR_INCOMPLETE_GRID_COUNT={complete_roi_slots - len(valid_roi_coords)}")
    print(f"ROI_MISSING_NOMINAL_GRID_COORDINATES={len(missing_nominal)}")
    print(f"ROI_NONNUMERIC_OR_MISSING_FIELD_COUNTS={invalid_counts}")
    print(f"ROI_ALL_3_FIELDS_PRESENT_AND_NUMERIC_FOR_ALL_169_HOURS={complete_forecast_values}")
    print("FIELD_UNITS=hs:m (Measures=0.01m); t:s (Measures=0.01s); dir:degrees (Measures=1degr.)")
    print(f"NEAREST_MATCHES={match_rows}")
    print(f"SHARED_NEAREST_GRID_COUNTS={dict(shared_grid_counts)}")
    print(f"OUTPUT_DIR={OUTPUT_DIR}")


if __name__ == "__main__":
    main()
