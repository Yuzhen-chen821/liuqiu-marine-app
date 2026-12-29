from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import tempfile
import unittest

from services import marine_history_ui
from services.marine_history import Observation, ParsedSource, initialize_database, ingest_source
from services.marine_history_snapshot import (
    CSV_FIELDS,
    SnapshotError,
    build_database_from_csv,
    export_snapshot,
)


class MarineHistorySnapshotTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.source_db = self.root / "source.duckdb"
        self.source_file = self.root / "synthetic_source.json"
        self.source_file.write_text('{"fixture":"synthetic test data only"}', encoding="utf-8")
        self.csv_path = self.root / "marine_history.csv"
        self.manifest_path = self.root / "marine_history_manifest.json"
        self.target_db = self.root / "deployment.duckdb"

        payloads = [
            {"Time": "2026-12-01T00:00:00+08:00", "WaveDirection": 0.0},
            {"Time": "2026-12-01T01:00:00+08:00", "WaveDirection": 350.0},
            {"Time": "2026-12-01T02:00:00+08:00", "WaveDirection": None},
        ]
        rows = []
        for index, payload in enumerate(payloads):
            observed_at = datetime.fromisoformat(payload["Time"])
            rows.append(
                Observation(
                    station_id="46714D",
                    observed_at_raw=payload["Time"],
                    observed_at=observed_at,
                    wave_height_m=(0.4 + index / 10),
                    wave_period_s=5.0 + index,
                    wave_direction_deg=payload["WaveDirection"],
                    wind_speed_ms=1.0 + index,
                    wind_direction_deg=90.0 + index,
                    sea_temperature_c=25.0 + index / 10,
                    raw_payload_json=json.dumps(payload, ensure_ascii=False),
                )
            )
        connection = initialize_database(self.source_db)
        try:
            self.ingest_result = ingest_source(
                connection,
                self.source_file,
                ParsedSource("O-B0075-002", tuple(rows), datetime.fromisoformat("2026-12-01T03:00:00+08:00")),
                "46714D",
            )
        finally:
            connection.close()
        self.expected = {
            "record_count": 3,
            "valid_wave_direction_count": 2,
            "minimum_observed_at": "2026-12-01T00:00:00+08:00",
            "maximum_observed_at": "2026-12-01T02:00:00+08:00",
        }

    def tearDown(self):
        self.temp.cleanup()

    def _export_test_snapshot(self):
        return export_snapshot(
            self.source_db,
            self.csv_path,
            self.manifest_path,
            license_confirmed=True,
            expected=self.expected,
        )

    def test_export_requires_explicit_license_confirmation(self):
        with self.assertRaisesRegex(SnapshotError, "授權"):
            export_snapshot(
                self.source_db,
                self.csv_path,
                self.manifest_path,
                license_confirmed=False,
                expected=self.expected,
            )
        self.assertFalse(self.csv_path.exists())
        self.assertFalse(self.manifest_path.exists())

    def test_export_and_build_preserve_all_columns_and_analysis(self):
        manifest = self._export_test_snapshot()
        self.assertEqual(manifest["record_count"], 3)
        self.assertEqual(manifest["valid_wave_direction_count"], 2)
        self.assertEqual(set(CSV_FIELDS), set(self.csv_path.read_text(encoding="utf-8").splitlines()[0].split(",")))

        result = build_database_from_csv(
            self.csv_path,
            self.manifest_path,
            self.target_db,
            expected=self.expected,
        )
        self.assertEqual(result["record_count"], 3)
        self.assertEqual(result["valid_wave_direction_count"], 2)

        import duckdb

        source_conn = duckdb.connect(str(self.source_db), read_only=True)
        target_conn = duckdb.connect(str(self.target_db), read_only=True)
        try:
            columns = ", ".join(CSV_FIELDS)
            source_rows = source_conn.execute(
                f"SELECT {columns} FROM marine_observations ORDER BY station_id, observed_at"
            ).fetchall()
            normalized_source_rows = []
            for source_row in source_rows:
                values = list(source_row)
                values[CSV_FIELDS.index("source_file")] = Path(values[CSV_FIELDS.index("source_file")]).name
                normalized_source_rows.append(tuple(values))
            target_rows = target_conn.execute(
                f"SELECT {columns} FROM marine_observations ORDER BY station_id, observed_at"
            ).fetchall()
            self.assertEqual(normalized_source_rows, target_rows)
            self.assertTrue(all(Path(row[CSV_FIELDS.index("source_file")]).name == row[CSV_FIELDS.index("source_file")] for row in target_rows))
        finally:
            source_conn.close()
            target_conn.close()

        source_analysis = marine_history_ui.get_history_analysis(
            "2026-12-01", "2026-12-01", self.source_db
        )
        target_analysis = marine_history_ui.get_history_analysis(
            "2026-12-01", "2026-12-01", self.target_db
        )
        source_analysis = dict(source_analysis)
        source_analysis["rows"] = [
            {**row, "source_file": Path(row["source_file"]).name}
            for row in source_analysis["rows"]
        ]
        self.assertEqual(source_analysis, target_analysis)
        self.assertEqual(source_analysis["observed_count"], 3)
        self.assertEqual(sum(source_analysis["wave_rose"].values()), 2)

    def test_tampered_csv_fails_sha256_before_database_creation(self):
        self._export_test_snapshot()
        with self.csv_path.open("a", encoding="utf-8") as handle:
            handle.write("\n")
        with self.assertRaisesRegex(SnapshotError, "SHA-256"):
            build_database_from_csv(self.csv_path, self.manifest_path, self.target_db)
        self.assertFalse(self.target_db.exists())

    def test_missing_snapshot_optional_mode_does_not_create_empty_database(self):
        result = build_database_from_csv(
            self.csv_path,
            self.manifest_path,
            self.target_db,
            optional=True,
        )
        self.assertIsNone(result)
        self.assertFalse(self.target_db.exists())

    def test_manifest_missing_license_confirmation_is_rejected(self):
        manifest = self._export_test_snapshot()
        manifest["license_confirmed"] = False
        self.manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        with self.assertRaisesRegex(SnapshotError, "授權確認"):
            build_database_from_csv(self.csv_path, self.manifest_path, self.target_db)
        self.assertFalse(self.target_db.exists())

    def test_existing_database_is_never_overwritten(self):
        self._export_test_snapshot()
        self.target_db.write_bytes(b"do not overwrite")
        with self.assertRaises(FileExistsError):
            build_database_from_csv(self.csv_path, self.manifest_path, self.target_db)
        self.assertEqual(self.target_db.read_bytes(), b"do not overwrite")


if __name__ == "__main__":
    unittest.main()
