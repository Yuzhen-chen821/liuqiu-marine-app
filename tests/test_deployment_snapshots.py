from __future__ import annotations

from datetime import datetime
import hashlib
import io
import json
from pathlib import Path
import tempfile
import unittest
import zipfile
from unittest import mock

import duckdb

from services import marine_api, tide_api, wave_watch_api
from services.deployment_snapshots import DeploymentSnapshotError, build_bundle, validate_bundle
from services.marine_history import Observation, ParsedSource, initialize_database, ingest_source
from services.marine_history_snapshot import export_snapshot


def _marine_json() -> bytes:
    return json.dumps({"Success": True, "Records": {"SeaSurfaceObs": {"Location": [{
        "Station": {"StationID": "46714D"},
        "StationObsTimes": {"StationObsTime": [{"DateTime": "2026-12-01T00:00:00+08:00",
            "WeatherElements": {"WaveHeight": "0.5", "WaveDirection": "180"}}]},
    }]}}}, ensure_ascii=False).encode()


def _tide_json() -> bytes:
    return json.dumps({"success": True, "records": {"TideForecasts": [{"Location": {
        "LocationId": "10013220", "LocationName": "屏東縣琉球鄉",
        "TimePeriods": {"Daily": [{"Date": "2027-01-01", "Time": [
            {"DateTime": "2027-01-01T01:00:00+08:00", "Tide": "滿潮",
             "TideHeights": {"AboveLocalMSL": "20"}}
        ]}]},
    }}]}}, ensure_ascii=False).encode()


def _wave_zip() -> bytes:
    kml = '''<?xml version="1.0"?><kml xmlns="http://www.opengis.net/kml/2.2"><Document>
      <Placemark id="fixture-wave"><name>小琉球浮標</name><description>測試資料</description>
      <Point><coordinates>120.3778,22.3169, 0</coordinates></Point></Placemark>
    </Document></kml>'''.encode("utf-8")
    kmz_buffer = io.BytesIO()
    with zipfile.ZipFile(kmz_buffer, "w", zipfile.ZIP_DEFLATED) as kmz:
        kmz.writestr("doc.kml", kml)
    outer_buffer = io.BytesIO()
    with zipfile.ZipFile(outer_buffer, "w", zipfile.ZIP_DEFLATED) as outer:
        outer.writestr("wave_fixture.kmz", kmz_buffer.getvalue())
    return outer_buffer.getvalue()


class DeploymentSnapshotTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.inputs = self.root / "input"
        self.inputs.mkdir()
        self.manifest_path = self.inputs / "deployment_manifest.json"
        self.output = self.root / "processed/deployment_snapshots"
        self.db_path = self.root / "processed/marine_history/marine_history.duckdb"

    def tearDown(self):
        self.temp.cleanup()

    def _history_inputs(self):
        source_db = self.root / "source.duckdb"
        source_file = self.root / "synthetic-source.json"
        source_file.write_text('{"synthetic":true}', encoding="utf-8")
        conn = initialize_database(source_db)
        observed = datetime.fromisoformat("2026-12-01T00:00:00+08:00")
        records = [
            Observation("46714D", observed.isoformat(), observed, 0.5, 5.0, 180.0,
                        2.0, 90.0, 26.0, '{"synthetic":true}')
        ]
        ingest_source(conn, source_file, ParsedSource("O-B0075-002", tuple(records), observed), "46714D")
        conn.close()
        csv_path = self.inputs / "marine_history.csv"
        history_manifest = self.inputs / "marine_history_manifest.json"
        summary = export_snapshot(source_db, csv_path, history_manifest, license_confirmed=True,
                                  expected={"record_count": 1, "valid_wave_direction_count": 1,
                                            "minimum_observed_at": observed.isoformat(),
                                            "maximum_observed_at": observed.isoformat()})
        return summary

    def _write_bundle(self, *, licensed=True):
        raw = {
            "marine": _marine_json(),
            "tide": _tide_json(),
            "wave_watch": _wave_zip(),
        }
        source_info = {
            "marine": ("marine_46714d.json", "O-B0075-001", "https://opendata.cwa.gov.tw/dataset/all/O-B0075-001"),
            "tide": ("tide_liuqiu.json", "F-A0021-001", "https://opendata.cwa.gov.tw/dataset/forecast/F-A0021-001"),
            "wave_watch": ("wave_watch_liuqiu.zip", "TDX Wave_Watch", "https://tdx.transportdata.tw/api/cwa/api/v1/MED/product/raster/analysis/Wave_Watch"),
        }
        entries = {}
        for name, body in raw.items():
            filename, product, url = source_info[name]
            (self.inputs / filename).write_bytes(body)
            entries[name] = {"filename": filename, "source_product": product, "source_url": url,
                             "retrieved_at": "2026-12-01T01:00:00+08:00",
                             "license_status": "confirmed" if licensed else "pending",
                             "license_basis": "合成測試明確標記，非真實資料授權聲明",
                             "attribution": "synthetic fixture", "sha256": hashlib.sha256(body).hexdigest()}
        history = self._history_inputs()
        csv_path = self.inputs / "marine_history.csv"
        history_manifest = self.inputs / "marine_history_manifest.json"
        entries["history"] = {
            "filename": csv_path.name, "source_manifest": history_manifest.name,
            "source_product": "O-B0075-002", "source_urls": [
                "https://data.gov.tw/dataset/122138",
                "https://opendata.cwa.gov.tw/dataset/observation/O-B0075-002",
            ],
            "license_status": "confirmed" if licensed else "pending",
            "license_basis": "合成測試明確標記，非真實資料授權聲明",
            "attribution": "synthetic test fixture",
            "sha256": hashlib.sha256(csv_path.read_bytes()).hexdigest(),
            "source_manifest_sha256": hashlib.sha256(history_manifest.read_bytes()).hexdigest(),
        }
        self.manifest_path.write_text(json.dumps({"schema_version": 1, "datasets": entries}), encoding="utf-8")
        expected = {"record_count": history["record_count"],
                    "valid_wave_direction_count": history["valid_wave_direction_count"],
                    "minimum_observed_at": history["minimum_observed_at"],
                    "maximum_observed_at": history["maximum_observed_at"]}
        return expected

    def test_optional_absent_bundle_creates_no_data_and_uses_no_api(self):
        with mock.patch.object(marine_api, "_request_latest", side_effect=AssertionError("API called")), \
             mock.patch.object(tide_api, "get_tide_data", side_effect=AssertionError("API called")), \
             mock.patch.object(wave_watch_api, "_request_archive", side_effect=AssertionError("API called")), \
             mock.patch.object(wave_watch_api, "_request_token", side_effect=AssertionError("token called")):
            result = build_bundle(self.inputs, self.manifest_path, self.output, self.db_path, optional=True)
        self.assertEqual(result, {"status": "absent", "api_calls": 0, "outputs": []})
        self.assertFalse(self.output.exists())
        self.assertFalse(self.db_path.exists())

    def test_pending_license_blocks_all_outputs(self):
        expected = self._write_bundle(licensed=False)
        with self.assertRaisesRegex(DeploymentSnapshotError, "授權尚未確認"):
            build_bundle(self.inputs, self.manifest_path, self.output, self.db_path, expected_history=expected)
        self.assertFalse(self.output.exists())
        self.assertFalse(self.db_path.exists())

    def test_crlf_checkout_transformation_is_rejected_and_exact_lf_bytes_build(self):
        expected = self._write_bundle(licensed=True)
        source_manifest = self.inputs / "marine_history_manifest.json"
        original = source_manifest.read_bytes().replace(b"\r\n", b"\n")
        source_manifest.write_bytes(original)
        outer = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        outer["datasets"]["history"]["source_manifest_sha256"] = hashlib.sha256(original).hexdigest()
        self.manifest_path.write_text(json.dumps(outer), encoding="utf-8")

        # 模擬 core.autocrlf 將 LF checkout 成 CRLF；hash 必須失敗，不做正規化或略過。
        source_manifest.write_bytes(original.replace(b"\n", b"\r\n"))
        with self.assertRaisesRegex(DeploymentSnapshotError, "SHA-256 不一致"):
            validate_bundle(self.inputs, self.manifest_path)
        self.assertFalse(self.output.exists())
        self.assertFalse(self.db_path.exists())

        # 還原 manifest 的核准 LF 位元組後，既有驗證與 builder 正常完成。
        source_manifest.write_bytes(original)
        result = build_bundle(self.inputs, self.manifest_path, self.output, self.db_path,
                              expected_history=expected)
        self.assertEqual(result["history_records"], 1)
        self.assertTrue(self.db_path.is_file())

    def test_history_only_manifest_builds_database_without_other_snapshot_services(self):
        expected = self._write_bundle(licensed=True)
        manifest = json.loads(self.manifest_path.read_text(encoding="utf-8"))
        manifest["datasets"] = {"history": manifest["datasets"]["history"]}
        self.manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
        for name in ("marine_46714d.json", "tide_liuqiu.json", "wave_watch_liuqiu.zip"):
            (self.inputs / name).unlink()
        with mock.patch.object(marine_api, "_request_latest", side_effect=AssertionError("API called")), \
             mock.patch.object(tide_api, "get_tide_data", side_effect=AssertionError("API called")), \
             mock.patch.object(wave_watch_api, "_request_archive", side_effect=AssertionError("API called")), \
             mock.patch.object(wave_watch_api, "_request_token", side_effect=AssertionError("token called")):
            result = build_bundle(self.inputs, self.manifest_path, self.output, self.db_path,
                                  expected_history=expected)
        self.assertEqual(result["snapshot_files"], 0)
        self.assertEqual(result["history_records"], 1)
        self.assertFalse((self.output / "marine_46714d.json").exists())
        self.assertTrue((self.output / "deployment_manifest.json").is_file())
        self.assertTrue((self.output / "marine_history_manifest.json").is_file())
        self.assertTrue(self.db_path.is_file())

    def test_authorized_synthetic_bundle_builds_offline_and_preserves_history_rows(self):
        expected = self._write_bundle(licensed=True)
        with mock.patch.object(marine_api, "_request_latest", side_effect=AssertionError("API called")), \
             mock.patch.object(tide_api, "get_tide_data", side_effect=AssertionError("API called")), \
             mock.patch.object(wave_watch_api, "_request_archive", side_effect=AssertionError("API called")), \
             mock.patch.object(wave_watch_api, "_request_token", side_effect=AssertionError("token called")):
            result = build_bundle(self.inputs, self.manifest_path, self.output, self.db_path,
                                  expected_history=expected)
        self.assertEqual(result["status"], "built")
        self.assertEqual(result["api_calls"], 0)
        self.assertEqual(result["snapshot_files"], 3)
        self.assertTrue((self.output / "marine_46714d.json").is_file())
        self.assertTrue((self.output / "tide_liuqiu.json").is_file())
        self.assertTrue((self.output / "wave_watch_liuqiu.zip").is_file())
        self.assertTrue((self.output / "deployment_manifest.json").is_file())
        self.assertTrue((self.output / "marine_history_manifest.json").is_file())
        conn = duckdb.connect(str(self.db_path), read_only=True)
        try:
            count, directions = conn.execute(
                "SELECT COUNT(*), COUNT(wave_direction_deg) FROM marine_observations WHERE station_id='46714D'"
            ).fetchone()
        finally:
            conn.close()
        self.assertEqual((count, directions), (1, 1))

    def test_hash_mismatch_stops_before_writing(self):
        expected = self._write_bundle(licensed=True)
        (self.inputs / "tide_liuqiu.json").write_bytes(b"changed")
        with self.assertRaisesRegex(DeploymentSnapshotError, "SHA-256"):
            build_bundle(self.inputs, self.manifest_path, self.output, self.db_path, expected_history=expected)
        self.assertFalse(self.output.exists())
        self.assertFalse(self.db_path.exists())


if __name__ == "__main__":
    unittest.main()
