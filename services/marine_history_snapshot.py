"""受授權 CSV 快照與 DuckDB 離線初始化工具。"""

from __future__ import annotations

import csv
from datetime import datetime, timezone
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import tempfile
from typing import Any

import duckdb

from services.marine_history import initialize_database


STATION_ID = "46714D"
SOURCE_URLS = {
    "O-B0075-001": "https://opendata.cwa.gov.tw/dataset/observation/O-B0075-001",
    "O-B0075-002": "https://opendata.cwa.gov.tw/dataset/observation/O-B0075-002",
}
CSV_FIELDS = (
    "station_id",
    "observed_at",
    "observed_at_raw",
    "wave_height_m",
    "wave_period_s",
    "wave_direction_deg",
    "wind_speed_ms",
    "wind_direction_deg",
    "sea_temperature_c",
    "source_product_code",
    "source_file",
    "source_file_sha256",
    "source_sent_at",
    "source_batch_id",
    "record_hash",
    "raw_payload_json",
    "imported_at",
)
NUMERIC_FIELDS = (
    "wave_height_m",
    "wave_period_s",
    "wave_direction_deg",
    "wind_speed_ms",
    "wind_direction_deg",
    "sea_temperature_c",
)
ROW_COMPARE_FIELDS = CSV_FIELDS
NULL_MARKER = "\\N"
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class SnapshotError(ValueError):
    """CSV 快照不符合資料契約。"""


def _parse_datetime(value: object, field: str, *, nullable: bool = False) -> datetime | None:
    text = "" if value is None else str(value).strip()
    if nullable and text in {"", NULL_MARKER, "NULL", "null"}:
        return None
    if not text or text in {NULL_MARKER, "NULL", "null"}:
        raise SnapshotError(f"{field} 缺失。")
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as exc:
        raise SnapshotError(f"{field} 不是有效 ISO 時間。") from exc
    if parsed.tzinfo is None:
        raise SnapshotError(f"{field} 缺少時區。")
    return parsed


def _parse_nullable_float(value: object, field: str) -> float | None:
    text = "" if value is None else str(value).strip()
    if text in {"", NULL_MARKER, "NULL", "null"}:
        return None
    try:
        number = float(text)
    except ValueError as exc:
        raise SnapshotError(f"{field} 不是數值或核准缺值標記。") from exc
    if not math.isfinite(number):
        raise SnapshotError(f"{field} 不可為 NaN 或無限值。")
    return number


def _record_hash(row: dict[str, Any]) -> str:
    values = {field: row[field] for field in NUMERIC_FIELDS}
    canonical = json.dumps(values, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return sha256(canonical.encode("utf-8")).hexdigest()


def _read_csv(csv_path: str | Path) -> list[dict[str, Any]]:
    path = Path(csv_path)
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None or set(reader.fieldnames) != set(CSV_FIELDS):
            raise SnapshotError("CSV 欄位不符合快照 schema；欄位須完整且不可多出或缺少。")
        rows: list[dict[str, Any]] = []
        seen: set[tuple[str, datetime]] = set()
        for line_number, raw in enumerate(reader, start=2):
            if None in raw:
                raise SnapshotError(f"第 {line_number} 列欄位數不符。")
            row: dict[str, Any] = {name: (raw.get(name) or "").strip() for name in CSV_FIELDS}
            if row["station_id"] != STATION_ID:
                raise SnapshotError(f"第 {line_number} 列測站不是 {STATION_ID}。")
            observed_at = _parse_datetime(row["observed_at"], "observed_at")
            row["observed_at_value"] = observed_at
            row["source_sent_at_value"] = _parse_datetime(row["source_sent_at"], "source_sent_at", nullable=True)
            row["imported_at_value"] = _parse_datetime(row["imported_at"], "imported_at")
            if not row["observed_at_raw"]:
                raise SnapshotError(f"第 {line_number} 列 observed_at_raw 缺失。")
            for field in NUMERIC_FIELDS:
                row[field] = _parse_nullable_float(row[field], field)
            if row["source_product_code"] not in SOURCE_URLS:
                raise SnapshotError(f"第 {line_number} 列來源產品代碼不受支援。")
            if not row["source_file"] or not row["source_batch_id"]:
                raise SnapshotError(f"第 {line_number} 列來源檔名或批次識別缺失。")
            if not SHA256_RE.fullmatch(row["source_file_sha256"]):
                raise SnapshotError(f"第 {line_number} 列 source_file_sha256 格式錯誤。")
            if not SHA256_RE.fullmatch(row["record_hash"]):
                raise SnapshotError(f"第 {line_number} 列 record_hash 格式錯誤。")
            try:
                json.loads(row["raw_payload_json"])
            except json.JSONDecodeError as exc:
                raise SnapshotError(f"第 {line_number} 列 raw_payload_json 不是有效 JSON。") from exc
            if _record_hash(row) != row["record_hash"]:
                raise SnapshotError(f"第 {line_number} 列 record_hash 與觀測數值不一致。")
            key = (STATION_ID, observed_at.astimezone(timezone.utc))
            if key in seen:
                raise SnapshotError(f"第 {line_number} 列與既有測站／觀測時間重複。")
            seen.add(key)
            rows.append(row)
    if not rows:
        raise SnapshotError("CSV 沒有觀測資料列。")
    return rows


def _summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    times = [row["observed_at_value"] for row in rows]
    products = sorted({row["source_product_code"] for row in rows})
    return {
        "station_id": STATION_ID,
        "record_count": len(rows),
        "valid_wave_direction_count": sum(row["wave_direction_deg"] is not None for row in rows),
        "minimum_observed_at": min(times).isoformat(),
        "maximum_observed_at": max(times).isoformat(),
        "source_products": products,
    }


def _check_expectations(summary: dict[str, Any], expected: dict[str, Any] | None) -> None:
    if not expected:
        return
    for name in ("record_count", "valid_wave_direction_count", "minimum_observed_at", "maximum_observed_at"):
        if name in expected and expected[name] is not None:
            actual = summary[name]
            if name.endswith("observed_at"):
                actual_dt = datetime.fromisoformat(actual).astimezone(timezone.utc)
                expected_dt = datetime.fromisoformat(str(expected[name]).replace("Z", "+00:00")).astimezone(timezone.utc)
                matches = actual_dt == expected_dt
            else:
                matches = actual == expected[name]
            if not matches:
                raise SnapshotError(f"完整性檢查 {name} 不符：實際值與設定值不同。")


def export_snapshot(
    source_db: str | Path,
    csv_path: str | Path,
    manifest_path: str | Path,
    *,
    license_confirmed: bool,
    expected: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """從 DuckDB 唯讀匯出；必須由操作者明確確認散布授權。"""
    if not license_confirmed:
        raise SnapshotError("未確認資料公開散布授權；停止匯出。")
    db_path, out_csv, out_manifest = Path(source_db), Path(csv_path), Path(manifest_path)
    if not db_path.is_file():
        raise SnapshotError("來源 DuckDB 不存在。")
    if out_csv.exists() or out_manifest.exists():
        raise FileExistsError("快照 CSV 或 manifest 已存在；不覆寫既有檔案。")
    conn = duckdb.connect(str(db_path), read_only=True)
    try:
        cursor = conn.execute(
            "SELECT " + ", ".join(CSV_FIELDS) + " FROM marine_observations WHERE station_id = ? ORDER BY observed_at",
            [STATION_ID],
        )
        db_rows = cursor.fetchall()
        source_rows: list[dict[str, Any]] = []
        for values in db_rows:
            source_rows.append(dict(zip(CSV_FIELDS, values)))
    finally:
        conn.close()
    if not source_rows:
        raise SnapshotError(f"來源資料庫沒有 {STATION_ID} 觀測資料。")

    out_csv.parent.mkdir(parents=True, exist_ok=True)
    out_manifest.parent.mkdir(parents=True, exist_ok=True)
    if out_csv.parent.resolve() != out_manifest.parent.resolve():
        raise SnapshotError("CSV 與 manifest 必須放在同一個私有快照目錄。")
    fd, temporary_name = tempfile.mkstemp(prefix="marine-history-", suffix=".csv.tmp", dir=out_csv.parent)
    os.close(fd)
    temporary_csv = Path(temporary_name)
    temporary_manifest = out_manifest.with_name(out_manifest.name + ".tmp")
    try:
        with temporary_csv.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS, lineterminator="\n")
            writer.writeheader()
            for db_row in source_rows:
                formatted = dict(db_row)
                # 原資料庫記錄可能含工作站絕對路徑；部署快照只保留來源檔名。
                formatted["source_file"] = Path(str(formatted["source_file"])).name
                for field in NUMERIC_FIELDS:
                    if formatted[field] is None:
                        formatted[field] = NULL_MARKER
                if formatted["source_sent_at"] is None:
                    formatted["source_sent_at"] = NULL_MARKER
                writer.writerow(formatted)
        validated_rows = _read_csv(temporary_csv)
        summary = _summary(validated_rows)
        _check_expectations(summary, expected)
        payload = {
            "snapshot_format_version": 1,
            "license_confirmed": True,
            "station_id": STATION_ID,
            "source_urls": {product: SOURCE_URLS[product] for product in summary["source_products"]},
            "source_products": summary["source_products"],
            "csv_sha256": sha256(temporary_csv.read_bytes()).hexdigest(),
            "snapshot_created_at": datetime.now(timezone.utc).isoformat(),
            **summary,
        }
        temporary_manifest.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(temporary_csv, out_csv)
        os.replace(temporary_manifest, out_manifest)
        return payload
    finally:
        temporary_csv.unlink(missing_ok=True)
        temporary_manifest.unlink(missing_ok=True)


def _validate_manifest(csv_path: Path, manifest_path: Path) -> dict[str, Any]:
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise SnapshotError("快照 manifest 無法讀取或 JSON 格式錯誤。") from exc
    if manifest.get("snapshot_format_version") != 1:
        raise SnapshotError("manifest snapshot_format_version 不支援。")
    if manifest.get("license_confirmed") is not True:
        raise SnapshotError("manifest 未註記授權確認；停止建立部署資料庫。")
    if manifest.get("station_id") != STATION_ID:
        raise SnapshotError(f"manifest 測站必須是 {STATION_ID}。")
    digest = sha256(csv_path.read_bytes()).hexdigest()
    if manifest.get("csv_sha256") != digest:
        raise SnapshotError("CSV SHA-256 與 manifest 不一致。")
    return manifest


def build_database_from_csv(
    csv_path: str | Path,
    manifest_path: str | Path,
    db_path: str | Path,
    *,
    expected: dict[str, Any] | None = None,
    optional: bool = False,
) -> dict[str, Any] | None:
    """驗證核准 CSV 後建立一次性 DuckDB；沒有快照時可安全略過。"""
    source_csv, source_manifest, destination = Path(csv_path), Path(manifest_path), Path(db_path)
    csv_exists, manifest_exists = source_csv.is_file(), source_manifest.is_file()
    if not csv_exists and not manifest_exists and optional:
        print("HISTORY_SNAPSHOT=ABSENT; database not created")
        return None
    if not csv_exists or not manifest_exists:
        raise SnapshotError("快照 CSV 與 manifest 必須同時存在。")
    if destination.exists():
        raise FileExistsError("目的 DuckDB 已存在；拒絕覆寫。")
    manifest = _validate_manifest(source_csv, source_manifest)
    rows = _read_csv(source_csv)
    summary = _summary(rows)
    _check_expectations(summary, manifest)
    _check_expectations(summary, expected)
    if manifest.get("record_count") != summary["record_count"]:
        raise SnapshotError("manifest record_count 與 CSV 筆數不一致。")
    if manifest.get("valid_wave_direction_count") != summary["valid_wave_direction_count"]:
        raise SnapshotError("manifest 有效波向筆數與 CSV 不一致。")
    if manifest.get("source_products") != summary["source_products"]:
        raise SnapshotError("manifest source_products 與 CSV 不一致。")

    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(prefix="marine-history-", suffix=".duckdb.tmp", dir=destination.parent)
    os.close(fd)
    temporary_db = Path(temporary_name)
    temporary_db.unlink()
    conn = initialize_database(temporary_db)
    try:
        conn.execute("BEGIN TRANSACTION")
        for row in rows:
            conn.execute(
                """INSERT INTO marine_observations (
                    station_id, observed_at, observed_at_raw, wave_height_m, wave_period_s,
                    wave_direction_deg, wind_speed_ms, wind_direction_deg, sea_temperature_c,
                    source_product_code, source_file, source_file_sha256, source_sent_at,
                    source_batch_id, record_hash, raw_payload_json, imported_at
                ) VALUES (?, ?::TIMESTAMPTZ, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?::TIMESTAMPTZ, ?, ?, ?::JSON, ?::TIMESTAMPTZ)""",
                [
                    row["station_id"], row["observed_at_value"], row["observed_at_raw"],
                    *[row[field] for field in NUMERIC_FIELDS], row["source_product_code"],
                    row["source_file"], row["source_file_sha256"], row["source_sent_at_value"],
                    row["source_batch_id"], row["record_hash"], row["raw_payload_json"],
                    row["imported_at_value"],
                ],
            )
        conn.execute("COMMIT")
        actual = conn.execute(
            """SELECT COUNT(*), COUNT(wave_direction_deg), MIN(observed_at), MAX(observed_at)
               FROM marine_observations WHERE station_id = ?""",
            [STATION_ID],
        ).fetchone()
        if actual[0] != summary["record_count"] or actual[1] != summary["valid_wave_direction_count"]:
            raise SnapshotError("建立後 DuckDB 筆數與輸入 CSV 不一致。")
        conn.close()
        os.replace(temporary_db, destination)
    except Exception:
        try:
            conn.close()
        except Exception:
            pass
        temporary_db.unlink(missing_ok=True)
        raise
    print(
        f"HISTORY_DB_CREATED=True station={STATION_ID} rows={summary['record_count']} "
        f"valid_wave_direction={summary['valid_wave_direction_count']} "
        f"csv_sha256={manifest['csv_sha256']}"
    )
    return summary
