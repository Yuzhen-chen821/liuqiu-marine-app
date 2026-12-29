from __future__ import annotations

from datetime import datetime
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from services.historical_coastal_analysis import (
    BIN_LABELS,
    analyze_historical_directions,
    angle_group,
    load_analysis,
    query_wave_directions,
)
from services.marine_history import Observation, ParsedSource, initialize_database, ingest_source
from services.marine_history_ui import _angle_history_svg, _coastal_stack_svg


def record(at: str, direction: float | None) -> Observation:
    return Observation("46714D", at, datetime.fromisoformat(at), 0.5, 5.0, direction, 2.0, 180.0, 26.0, "{}")


class HistoricalCoastalAnalysisTests(unittest.TestCase):
    def test_bin_boundaries_are_complete_mutually_exclusive_and_reject_invalid(self):
        cases = {0: 0, 45: 0, 45.0001: 1, 90: 1, 90.0001: 2, 135: 2, 135.0001: 3, 180: 3}
        for angle, expected in cases.items():
            self.assertEqual(angle_group(angle), expected)
        for invalid in (None, -0.1, 180.1, float("nan"), "bad"):
            self.assertIsNone(angle_group(invalid))
        self.assertEqual(len(BIN_LABELS), 4)

    def test_missing_wave_direction_is_excluded_without_imputation(self):
        observed = [
            {"observed_at": "t1", "wave_direction_deg": 0},
            {"observed_at": "t2", "wave_direction_deg": None},
            {"observed_at": "t3", "wave_direction_deg": 360},
        ]
        result = analyze_historical_directions(observed)
        self.assertEqual(result["valid_wave_direction_count"], 2)
        for sites in result["scales"].values():
            self.assertEqual(len(sites), 6)
            for site in sites:
                self.assertEqual(site["valid_count"], 2)
                self.assertEqual(site["excluded_missing_wave_direction"], 1)
                self.assertEqual(sum(item["count"] for item in site["bins"]), 2)
                self.assertAlmostEqual(sum(item["percent"] for item in site["bins"]), 100.0)

    def test_50_100_200_scales_are_separate_and_stats_match_angles(self):
        observed = [{"observed_at": "t", "wave_direction_deg": 180.0}]
        result = analyze_historical_directions(observed)
        for scale in (50, 100, 200):
            self.assertEqual(result["scales"][scale][0]["scale_m"], scale)
            self.assertEqual(sum(x["count"] for x in result["scales"][scale][0]["bins"]), 1)
            angle = result["scales"][scale][0]["series"][0]["angle_deg"]
            self.assertAlmostEqual(result["scales"][scale][0]["mean_angle_deg"], angle)
            self.assertAlmostEqual(result["scales"][scale][0]["median_angle_deg"], angle)

    def test_database_date_filter_is_inclusive_in_taipei_and_parameterized(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            db = root / "history.duckdb"
            source = root / "source.xml"
            source.write_text("fixture", encoding="utf-8")
            conn = initialize_database(db)
            parsed = ParsedSource("O-B0075-002", (
                record("2026-12-01T00:00:00+08:00", 25),
                record("2026-12-01T23:00:00+08:00", 35),
                record("2026-12-02T00:00:00+08:00", 45),
            ), None)
            ingest_source(conn, source, parsed)
            rows = query_wave_directions(conn, "2026-12-01", "2026-12-01")
            with self.assertRaises(ValueError):
                query_wave_directions(conn, "2026-12-01' OR 1=1 --", "2026-12-01")
            conn.close()
            self.assertEqual([x["wave_direction_deg"] for x in rows], [25, 35])
            self.assertEqual(len(rows), 2)

    def test_real_database_full_period_has_complete_disjoint_groups(self):
        result = load_analysis("2026-11-27", "2026-12-27")
        self.assertEqual(result["valid_wave_direction_count"], 717)
        for scale in (50, 100, 200):
            sites = result["scales"][scale]
            self.assertEqual(len(sites), 6)
            self.assertEqual(sum(site["valid_count"] for site in sites), 6 * 717)
            for site in sites:
                self.assertEqual(sum(item["count"] for item in site["bins"]), site["valid_count"])
                self.assertAlmostEqual(sum(item["percent"] for item in site["bins"]), 100.0, places=8)
                self.assertEqual(len(site["series"]), 717)

    def test_analysis_isolated_from_all_api_clients(self):
        from services import marine_api, tide_api, wave_watch_api

        with mock.patch.object(marine_api, "get_marine_data", side_effect=AssertionError("API called")), \
             mock.patch.object(tide_api, "get_tide_data", side_effect=AssertionError("API called")), \
             mock.patch.object(wave_watch_api, "get_wave_watch_data", side_effect=AssertionError("API called")):
            result = load_analysis("2026-12-01", "2026-12-02")
        self.assertEqual(result["valid_wave_direction_count"], 48)

    def test_svg_views_include_all_sites_and_angle_trace(self):
        result = analyze_historical_directions([
            {"observed_at": datetime.fromisoformat("2026-12-01T00:00:00+08:00"), "wave_direction_deg": 45}
        ])
        sites = result["scales"][100]
        self.assertEqual(_coastal_stack_svg(sites).count("<rect"), 28)  # 24 data segments plus four legend swatches.
        chart = _angle_history_svg(sites[0])
        self.assertIn("最小夾角", chart)
        self.assertEqual(chart.count("<circle"), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
