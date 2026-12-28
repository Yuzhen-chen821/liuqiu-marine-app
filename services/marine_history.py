"""Local, idempotent DuckDB history storage for CWA buoy observations."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timezone
from hashlib import sha256
import json
import math
from pathlib import Path
import uuid
import xml.etree.ElementTree as ET
import zipfile
from zoneinfo import ZoneInfo

import duckdb


TAIPEI = ZoneInfo("Asia/Taipei")
NS = {"c": "urn:cwa:gov:tw:cwacommon:0.1"}
CORE_FIELDS = (
    "wave_height_m",
    "wave_period_s",
    "wave_direction_deg",
    "wind_speed_ms",
    "wind_direction_deg",
    "sea_temperature_c",
)
SOURCE_PRIORITY = {"O-B0075-001": 1, "O-B0075-002": 2}


@dataclass(frozen=True)
class Observation:
    station_id: str
    observed_at_raw: str
    observed_at: datetime
    wave_height_m: float | None
    wave_period_s: float | None
    wave_direction_deg: float | None
    wind_speed_ms: float | None
    wind_direction_deg: float | None
    sea_temperature_c: float | None
    raw_payload_json: str

    def values(self) -> dict[str, float | None]:
        return {name: getattr(self, name) for name in CORE_FIELDS}


@dataclass(frozen=True)
class ParsedSource:
    product_code: str
    records: tuple[Observation, ...]
    source_sent_at: datetime | None


def _parse_time(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError(f"觀測時間缺少時區：{value}")
    return parsed


def _nullable_float(value: object) -> float | None:
    if value is None:
        return None
    text = str(value).strip()
    if text.lower() in {"", "none", "null", "--", "-"}:
        return None
    number = float(text)
    return number if math.isfinite(number) else None


def _obs(station_id: str, observed_at_raw: str, fields: dict[str, object], payload: object) -> Observation:
    return Observation(
        station_id=station_id,
        observed_at_raw=observed_at_raw,
        observed_at=_parse_time(observed_at_raw),
        wave_height_m=_nullable_float(fields.get("WaveHeight")),
        wave_period_s=_nullable_float(fields.get("WavePeriod")),
        wave_direction_deg=_nullable_float(fields.get("WaveDirection")),
        wind_speed_ms=_nullable_float(fields.get("WindSpeed")),
        wind_direction_deg=_nullable_float(fields.get("WindDirection")),
        sea_temperature_c=_nullable_float(fields.get("SeaTemperature")),
        raw_payload_json=json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")),
    )


def parse_o_b0075_002(zip_path: str | Path, station_id: str = "46714D") -> ParsedSource:
    """Read just the requested station XML member from a CWA 30-day ZIP."""
    with zipfile.ZipFile(zip_path) as archive:
        member = f"{station_id}.xml"
        if member not in archive.namelist():
            raise ValueError(f"ZIP 中找不到測站檔案：{member}")
        root = ET.fromstring(archive.read(member))
    sent_el = root.find("c:Sent", NS)
    sent = _parse_time(sent_el.text) if sent_el is not None and sent_el.text else None
    records: list[Observation] = []
    for node in root.findall(".//c:StationObsTime", NS):
        dt_el = node.find("c:DataTime", NS)
        if dt_el is None or not dt_el.text:
            raise ValueError("XML 觀測列缺少 DataTime")
        weather = node.find("c:WeatherElements", NS)
        if weather is None:
            fields: dict[str, object] = {}
        else:
            fields = {x.tag.rsplit("}", 1)[-1]: x.text for x in weather.iter() if len(x) == 0}
        records.append(_obs(station_id, dt_el.text, fields, ET.tostring(node, encoding="unicode")))
    if not records:
        raise ValueError(f"{member} 沒有觀測列")
    return ParsedSource("O-B0075-002", tuple(records), sent)


def parse_o_b0075_001(json_path: str | Path, station_id: str = "46714D") -> ParsedSource:
    data = json.loads(Path(json_path).read_text(encoding="utf-8-sig"))
    records: list[Observation] = []
    locations = data.get("Records", {}).get("SeaSurfaceObs", {}).get("Location", [])
    for location in locations:
        station = location.get("Station", {})
        if station.get("StationID") != station_id:
            continue
        for item in location.get("StationObsTimes", {}).get("StationObsTime", []):
            weather = item.get("WeatherElements", {})
            anemometer = weather.get("PrimaryAnemometer", {})
            fields = {
                "WaveHeight": weather.get("WaveHeight"),
                "WavePeriod": weather.get("WavePeriod"),
                "WaveDirection": weather.get("WaveDirection"),
                "WindSpeed": anemometer.get("WindSpeed"),
                "WindDirection": anemometer.get("WindDirection"),
                "SeaTemperature": weather.get("SeaTemperature"),
            }
            records.append(_obs(station_id, item["DateTime"], fields, item))
    if not records:
        raise ValueError(f"JSON 中找不到測站 {station_id} 的觀測列")
    sent_raw = data.get("Sent") or data.get("Records", {}).get("Sent")
    sent = _parse_time(sent_raw) if sent_raw else None
    return ParsedSource("O-B0075-001", tuple(records), sent)


def initialize_database(db_path: str | Path) -> duckdb.DuckDBPyConnection:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = duckdb.connect(str(path))
    conn.execute("""
        CREATE TABLE IF NOT EXISTS marine_observations (
            station_id VARCHAR NOT NULL,
            observed_at TIMESTAMPTZ NOT NULL,
            observed_at_raw VARCHAR NOT NULL,
            wave_height_m DOUBLE,
            wave_period_s DOUBLE,
            wave_direction_deg DOUBLE,
            wind_speed_ms DOUBLE,
            wind_direction_deg DOUBLE,
            sea_temperature_c DOUBLE,
            source_product_code VARCHAR NOT NULL,
            source_file VARCHAR NOT NULL,
            source_file_sha256 VARCHAR NOT NULL,
            source_sent_at TIMESTAMPTZ,
            source_batch_id VARCHAR NOT NULL,
            record_hash VARCHAR NOT NULL,
            raw_payload_json JSON NOT NULL,
            imported_at TIMESTAMPTZ NOT NULL,
            PRIMARY KEY (station_id, observed_at)
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS observation_ingest_runs (
            batch_id VARCHAR PRIMARY KEY,
            station_id VARCHAR NOT NULL,
            source_product_code VARCHAR NOT NULL,
            source_file VARCHAR NOT NULL,
            source_file_sha256 VARCHAR NOT NULL,
            source_sent_at TIMESTAMPTZ,
            started_at TIMESTAMPTZ NOT NULL,
            finished_at TIMESTAMPTZ NOT NULL,
            filtered_raw_records BIGINT NOT NULL,
            inserted_records BIGINT NOT NULL,
            duplicate_records BIGINT NOT NULL,
            conflicting_records BIGINT NOT NULL,
            status VARCHAR NOT NULL,
            notes VARCHAR
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS observation_revisions (
            revision_id VARCHAR PRIMARY KEY,
            station_id VARCHAR NOT NULL,
            observed_at TIMESTAMPTZ NOT NULL,
            retained_product_code VARCHAR NOT NULL,
            incoming_product_code VARCHAR NOT NULL,
            retained_record_hash VARCHAR NOT NULL,
            incoming_record_hash VARCHAR NOT NULL,
            retained_payload_json JSON NOT NULL,
            incoming_payload_json JSON NOT NULL,
            decision VARCHAR NOT NULL,
            batch_id VARCHAR NOT NULL,
            recorded_at TIMESTAMPTZ NOT NULL,
            UNIQUE (station_id, observed_at, retained_record_hash, incoming_record_hash, incoming_product_code, batch_id)
        )
    """)
    return conn


def open_history_database(db_path: str | Path) -> duckdb.DuckDBPyConnection:
    """Open an existing history database read-only for query callers."""
    path = Path(db_path)
    if not path.is_file():
        raise FileNotFoundError(path)
    return duckdb.connect(str(path), read_only=True)


def _record_hash(record: Observation) -> str:
    canonical = json.dumps(record.values(), sort_keys=True, separators=(",", ":"), allow_nan=False)
    return sha256(canonical.encode("utf-8")).hexdigest()


def _record_dict(record: Observation) -> dict[str, object]:
    return {"station_id": record.station_id, "observed_at": record.observed_at.isoformat(), **record.values()}


def _source_rank(product: str) -> int:
    return SOURCE_PRIORITY.get(product, 0)


def _prefer_incoming(existing_product: str, incoming_product: str, existing_sent: datetime | None, incoming_sent: datetime | None) -> bool:
    old_rank, new_rank = _source_rank(existing_product), _source_rank(incoming_product)
    if new_rank != old_rank:
        return new_rank > old_rank
    if incoming_sent and existing_sent and incoming_sent != existing_sent:
        return incoming_sent > existing_sent
    return False


def ingest_source(
    conn: duckdb.DuckDBPyConnection,
    source_path: str | Path,
    parsed: ParsedSource,
    station_id: str = "46714D",
) -> dict[str, int | str]:
    path = Path(source_path)
    file_hash = sha256(path.read_bytes()).hexdigest()
    relative_path = str(path)
    batch_id = str(uuid.uuid4())
    started_at = datetime.now(timezone.utc)
    inserted = duplicates = conflicts = 0
    seen: set[tuple[str, datetime]] = set()
    conn.execute("BEGIN TRANSACTION")
    try:
        for rec in parsed.records:
            if rec.station_id != station_id:
                continue
            key = (rec.station_id, rec.observed_at.astimezone(timezone.utc))
            if key in seen:
                duplicates += 1
            seen.add(key)
            rec_hash = _record_hash(rec)
            current = conn.execute("""
                SELECT observed_at_raw, wave_height_m, wave_period_s, wave_direction_deg,
                       wind_speed_ms, wind_direction_deg, sea_temperature_c,
                       source_product_code, source_file, source_file_sha256,
                       source_sent_at, source_batch_id, record_hash, raw_payload_json
                FROM marine_observations WHERE station_id = ? AND observed_at = ?
            """, [rec.station_id, rec.observed_at]).fetchone()
            if current is None:
                conn.execute("""
                    INSERT INTO marine_observations VALUES
                    (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, [rec.station_id, rec.observed_at, rec.observed_at_raw, *[rec.values()[f] for f in CORE_FIELDS],
                      parsed.product_code, relative_path, file_hash, parsed.source_sent_at, batch_id, rec_hash,
                      rec.raw_payload_json, datetime.now(timezone.utc)])
                inserted += 1
                continue

            if current[12] == rec_hash:
                duplicates += 1
                continue

            conflicts += 1
            use_incoming = _prefer_incoming(current[7], parsed.product_code, current[10], parsed.source_sent_at)
            decision = (
                f"保留 {parsed.product_code}：來源優先序／資料發布時間較新"
                if use_incoming else f"保留既有 {current[7]}：來源優先序較高或發布時間不較新"
            )
            retained_payload = rec.raw_payload_json if use_incoming else current[13]
            incoming_payload = current[13] if use_incoming else rec.raw_payload_json
            retained_hash = rec_hash if use_incoming else current[12]
            incoming_hash = current[12] if use_incoming else rec_hash
            retained_product = parsed.product_code if use_incoming else current[7]
            incoming_product = parsed.product_code if not use_incoming else current[7]
            revision_exists = conn.execute("""
                SELECT 1 FROM observation_revisions
                WHERE station_id = ? AND observed_at = ? AND retained_record_hash = ?
                  AND incoming_record_hash = ? AND incoming_product_code = ?
                LIMIT 1
            """, [rec.station_id, rec.observed_at, retained_hash, incoming_hash, incoming_product]).fetchone()
            if not revision_exists:
                conn.execute("""
                    INSERT INTO observation_revisions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, [str(uuid.uuid4()), rec.station_id, rec.observed_at, retained_product,
                      incoming_product, retained_hash, incoming_hash, retained_payload, incoming_payload,
                      decision, batch_id, datetime.now(timezone.utc)])
            if use_incoming:
                conn.execute("""
                    UPDATE marine_observations SET observed_at_raw = ?, wave_height_m = ?, wave_period_s = ?,
                        wave_direction_deg = ?, wind_speed_ms = ?, wind_direction_deg = ?, sea_temperature_c = ?,
                        source_product_code = ?, source_file = ?, source_file_sha256 = ?, source_sent_at = ?,
                        source_batch_id = ?, record_hash = ?, raw_payload_json = ?, imported_at = ?
                    WHERE station_id = ? AND observed_at = ?
                """, [rec.observed_at_raw, *[rec.values()[f] for f in CORE_FIELDS], parsed.product_code,
                      relative_path, file_hash, parsed.source_sent_at, batch_id, rec_hash, rec.raw_payload_json,
                      datetime.now(timezone.utc), rec.station_id, rec.observed_at])
        finished_at = datetime.now(timezone.utc)
        conn.execute("""
            INSERT INTO observation_ingest_runs VALUES
            (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, [batch_id, station_id, parsed.product_code, relative_path, file_hash, parsed.source_sent_at,
              started_at, finished_at, len(parsed.records), inserted, duplicates, conflicts, "completed",
              "同鍵優先 O-B0075-002；同產品採較新 CWA Sent；衝突雙方寫入 observation_revisions"])
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    return {"batch_id": batch_id, "inserted": inserted, "duplicates": duplicates, "conflicts": conflicts,
            "raw_records": len(parsed.records), "product_code": parsed.product_code}


def _bound(value: str | date | datetime) -> datetime:
    if isinstance(value, datetime):
        result = value
    elif isinstance(value, date):
        result = datetime.combine(value, time.min, tzinfo=TAIPEI)
    else:
        text = str(value)
        try:
            if len(text) == 10:
                result = datetime.combine(date.fromisoformat(text), time.min, tzinfo=TAIPEI)
            else:
                result = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError("日期請使用 ISO 格式；時間需附時區，例如 2026-12-01T00:00:00+08:00") from exc
    if result.tzinfo is None:
        raise ValueError("日期時間必須包含時區")
    return result.astimezone(timezone.utc)


def _range_args(station_id: str, start: str | date | datetime, end: str | date | datetime) -> list[object]:
    if not isinstance(station_id, str) or not station_id or len(station_id) > 32:
        raise ValueError("station_id 必須為 1–32 字元的字串")
    start_dt, end_dt = _bound(start), _bound(end)
    if end_dt <= start_dt:
        raise ValueError("end 必須晚於 start；查詢採 [start, end) 半開區間")
    return [station_id, start_dt, end_dt]


def query_observations(conn: duckdb.DuckDBPyConnection, station_id: str, start: str | date | datetime,
                       end: str | date | datetime) -> list[dict[str, object]]:
    rows = conn.execute("""
        SELECT station_id, observed_at, observed_at_raw, wave_height_m, wave_period_s,
               wave_direction_deg, wind_speed_ms, wind_direction_deg, sea_temperature_c,
               source_product_code, source_file, source_batch_id
        FROM marine_observations
        WHERE station_id = ? AND observed_at >= ? AND observed_at < ?
        ORDER BY observed_at
    """, _range_args(station_id, start, end)).fetchall()
    columns = ["station_id", "observed_at", "observed_at_raw", *CORE_FIELDS,
               "source_product_code", "source_file", "source_batch_id"]
    return [dict(zip(columns, row)) for row in rows]


_AGGREGATE_SQL = """
    SELECT DATE_TRUNC('{period}', observed_at AT TIME ZONE 'Asia/Taipei') AS period_start,
           COUNT(*) AS observations,
           AVG(wave_height_m) AS mean_wave_height_m, MAX(wave_height_m) AS max_wave_height_m,
           MIN(wave_height_m) AS min_wave_height_m,
           AVG(wave_period_s) AS mean_wave_period_s, MAX(wave_period_s) AS max_wave_period_s,
           MIN(wave_period_s) AS min_wave_period_s,
           (DEGREES(ATAN2(AVG(SIN(RADIANS(wave_direction_deg))), AVG(COS(RADIANS(wave_direction_deg))))) + 360) % 360 AS circular_mean_wave_direction_deg,
           MAX(wave_direction_deg) AS max_wave_direction_deg, MIN(wave_direction_deg) AS min_wave_direction_deg,
           AVG(wind_speed_ms) AS mean_wind_speed_ms, MAX(wind_speed_ms) AS max_wind_speed_ms,
           MIN(wind_speed_ms) AS min_wind_speed_ms,
           (DEGREES(ATAN2(AVG(SIN(RADIANS(wind_direction_deg))), AVG(COS(RADIANS(wind_direction_deg))))) + 360) % 360 AS circular_mean_wind_direction_deg,
           MAX(wind_direction_deg) AS max_wind_direction_deg, MIN(wind_direction_deg) AS min_wind_direction_deg,
           AVG(sea_temperature_c) AS mean_sea_temperature_c, MAX(sea_temperature_c) AS max_sea_temperature_c,
           MIN(sea_temperature_c) AS min_sea_temperature_c,
           COUNT(wave_height_m) AS wave_height_valid, COUNT(wave_period_s) AS wave_period_valid,
           COUNT(wave_direction_deg) AS wave_direction_valid, COUNT(wind_speed_ms) AS wind_speed_valid,
           COUNT(wind_direction_deg) AS wind_direction_valid, COUNT(sea_temperature_c) AS sea_temperature_valid
    FROM marine_observations
    WHERE station_id = ? AND observed_at >= ? AND observed_at < ?
    GROUP BY period_start ORDER BY period_start
"""


def _aggregate(conn: duckdb.DuckDBPyConnection, period: str, station_id: str,
               start: str | date | datetime, end: str | date | datetime) -> list[dict[str, object]]:
    # period is selected only from these internal constants, never from user input.
    if period not in {"day", "month"}:
        raise ValueError("unsupported aggregation period")
    cursor = conn.execute(_AGGREGATE_SQL.format(period=period), _range_args(station_id, start, end))
    cols = [d[0] for d in cursor.description]
    results = [dict(zip(cols, row)) for row in cursor.fetchall()]
    for row in results:
        for key in ("circular_mean_wave_direction_deg", "circular_mean_wind_direction_deg"):
            value = row[key]
            if value is not None and math.isclose(float(value), 360.0, abs_tol=1e-9):
                row[key] = 0.0
    return results


def daily_statistics(conn: duckdb.DuckDBPyConnection, station_id: str, start: str | date | datetime,
                     end: str | date | datetime) -> list[dict[str, object]]:
    return _aggregate(conn, "day", station_id, start, end)


def monthly_statistics(conn: duckdb.DuckDBPyConnection, station_id: str, start: str | date | datetime,
                       end: str | date | datetime) -> list[dict[str, object]]:
    return _aggregate(conn, "month", station_id, start, end)


def _direction_distribution(conn: duckdb.DuckDBPyConnection, direction_column: str, station_id: str,
                            start: str | date | datetime, end: str | date | datetime) -> list[dict[str, object]]:
    labels = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE", "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]
    if direction_column not in {"wave_direction_deg", "wind_direction_deg"}:
        raise ValueError("unsupported direction column")
    sql = """
        SELECT CAST(FLOOR((((wave_direction_deg % 360) + 360) % 360 + 11.25) / 22.5) AS INTEGER) % 16 AS sector,
               COUNT(*) AS observations
        FROM marine_observations
        WHERE station_id = ? AND observed_at >= ? AND observed_at < ? AND wave_direction_deg IS NOT NULL
        GROUP BY sector ORDER BY sector
    """
    sql = sql.replace("wave_direction_deg", direction_column)
    rows = conn.execute(sql, _range_args(station_id, start, end)).fetchall()
    return [{"sector": labels[sector], "observations": count} for sector, count in rows]


def wave_direction_distribution(conn: duckdb.DuckDBPyConnection, station_id: str,
                                start: str | date | datetime, end: str | date | datetime) -> list[dict[str, object]]:
    return _direction_distribution(conn, "wave_direction_deg", station_id, start, end)


def wind_direction_distribution(conn: duckdb.DuckDBPyConnection, station_id: str,
                                start: str | date | datetime, end: str | date | datetime) -> list[dict[str, object]]:
    return _direction_distribution(conn, "wind_direction_deg", station_id, start, end)

