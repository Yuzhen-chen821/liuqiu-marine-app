"""Historical buoy wave-from direction versus static coastal proxy bearings."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from functools import lru_cache
import math
from pathlib import Path
import statistics
import threading
from typing import Iterable, Mapping

from services.marine_history import TAIPEI
from services.wave_orientation import SCALES_M, STATIC_ORIENTATION, angular_difference_deg, normalize_bearing


BIN_LABELS = ("0–45°", ">45–90°", ">90–135°", ">135–180°")
BIN_COLORS = ("#1b9e77", "#66a61e", "#e6ab02", "#d95f02")
STATION_ID = "46714D"
DEFAULT_DB_PATH = Path(__file__).resolve().parents[1] / "data/processed/marine_history/marine_history.duckdb"
_ANALYSIS_LOCK = threading.RLock()


def angle_group(angle: float | None) -> int | None:
    """Return the mutually exclusive 45-degree bin index, preserving endpoints."""
    if angle is None:
        return None
    try:
        value = float(angle)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(value) or not 0 <= value <= 180:
        return None
    if value <= 45:
        return 0
    if value <= 90:
        return 1
    if value <= 135:
        return 2
    return 3


def orientation_rows_by_scale(rows_by_scale: Mapping[int, Iterable[Mapping[str, object]]] | None = None) -> dict[int, list[dict[str, object]]]:
    source = rows_by_scale or STATIC_ORIENTATION["rows_by_scale"]
    normalized: dict[int, list[dict[str, object]]] = {}
    for scale in SCALES_M:
        rows = [dict(row) for row in source[scale]]
        if len(rows) != 6:
            raise ValueError(f"{scale} 公尺尺度需有六個景點朝向，實際 {len(rows)} 筆")
        if len({str(row["attraction_id"]) for row in rows}) != 6:
            raise ValueError(f"{scale} 公尺尺度景點 ID 不唯一")
        for row in rows:
            bearing = normalize_bearing(row.get("sea_normal_true_bearing_deg"))
            if bearing is None:
                raise ValueError(f"景點 {row.get('attraction_id')} 缺少有效向海法線")
            row["sea_normal_true_bearing_deg"] = bearing
        normalized[scale] = rows
    return normalized


def query_wave_directions(conn, start: date | str, end: date | str) -> list[dict[str, object]]:
    """Read non-missing buoy wave directions for inclusive Taipei dates."""
    start_date = date.fromisoformat(start) if isinstance(start, str) else start
    end_date = date.fromisoformat(end) if isinstance(end, str) else end
    if end_date < start_date:
        raise ValueError("結束日期不可早於開始日期")
    first = datetime.combine(start_date, time.min, TAIPEI)
    exclusive = datetime.combine(end_date + timedelta(days=1), time.min, TAIPEI)
    rows = conn.execute("""
        SELECT observed_at, wave_direction_deg
        FROM marine_observations
        WHERE station_id = ? AND observed_at >= ? AND observed_at < ? AND wave_direction_deg IS NOT NULL
        ORDER BY observed_at
    """, [STATION_ID, first, exclusive]).fetchall()
    return [{"observed_at": row[0], "wave_direction_deg": row[1]} for row in rows]


def analyze_historical_directions(
    observations: Iterable[Mapping[str, object]],
    rows_by_scale: Mapping[int, Iterable[Mapping[str, object]]] | None = None,
) -> dict[str, object]:
    """Compare every valid wave-from observation with six proxy normals at 3 scales."""
    orientations = orientation_rows_by_scale(rows_by_scale)
    source_records = list(observations)
    valid: list[dict[str, object]] = []
    for item in source_records:
        direction = normalize_bearing(item.get("wave_direction_deg"))
        if direction is None:
            continue
        valid.append({"observed_at": item.get("observed_at"), "wave_direction_deg": direction})

    results: dict[int, list[dict[str, object]]] = {}
    for scale in SCALES_M:
        sites = []
        for site in orientations[scale]:
            normal = float(site["sea_normal_true_bearing_deg"])
            angle_records = [
                {"observed_at": item["observed_at"], "wave_direction_deg": item["wave_direction_deg"],
                 "angle_deg": angular_difference_deg(normal, item["wave_direction_deg"])}
                for item in valid
            ]
            angles = [float(row["angle_deg"]) for row in angle_records if row["angle_deg"] is not None]
            counts = [sum(angle_group(value) == index for value in angles) for index in range(4)]
            denominator = len(angles)
            sites.append({
                "attraction_id": str(site["attraction_id"]),
                "attraction_name": str(site["attraction_name"]),
                "scale_m": scale,
                "normal_bearing_deg": normal,
                "valid_count": denominator,
                "excluded_missing_wave_direction": len(source_records) - len(valid),
                "bins": [
                    {"label": BIN_LABELS[i], "count": counts[i],
                     "percent": 100 * counts[i] / denominator if denominator else 0.0}
                    for i in range(4)
                ],
                "mean_angle_deg": statistics.fmean(angles) if angles else None,
                "median_angle_deg": statistics.median(angles) if angles else None,
                "series": angle_records,
            })
        results[scale] = sites
    return {"valid_wave_direction_count": len(valid), "scales": results}


@lru_cache(maxsize=32)
def _load_cached(path: str, start_text: str, end_text: str) -> dict[str, object]:
    from services.marine_history import open_history_database

    with _ANALYSIS_LOCK:
        conn = open_history_database(path)
        try:
            records = query_wave_directions(conn, start_text, end_text)
        finally:
            conn.close()
    return analyze_historical_directions(records)


def load_analysis(start: date | str, end: date | str, db_path: str | Path = DEFAULT_DB_PATH) -> dict[str, object]:
    """Open a short-lived read-only connection; cache each selected date range."""
    start_text = start.isoformat() if isinstance(start, date) else str(start)
    end_text = end.isoformat() if isinstance(end, date) else str(end)
    return _load_cached(str(Path(db_path).resolve()), start_text, end_text)
