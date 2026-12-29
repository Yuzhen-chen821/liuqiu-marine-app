from __future__ import annotations

from datetime import datetime
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from services.marine_history import Observation, ParsedSource, initialize_database, ingest_source
from services import marine_history_ui as history_ui


def observation(at: str, wave_height: float | None, wave_direction: float | None,
                wind_speed: float | None, wind_direction: float | None) -> Observation:
    return Observation(
        "46714D", at, datetime.fromisoformat(at), wave_height, 5.0,
        wave_direction, wind_speed, wind_direction, 26.0, '{"fixture":true}',
    )


class MarineHistoryUITests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.db = self.root / "history.duckdb"
        self.source = self.root / "source.xml"
        self.source.write_text("fixture", encoding="utf-8")
        conn = initialize_database(self.db)
        records = (
            observation("2026-12-01T00:00:00+08:00", 0.5, 359.0, 2.0, 359.0),
            observation("2026-12-01T02:00:00+08:00", None, 1.0, None, 1.0),
            observation("2026-12-03T00:00:00+08:00", 0.8, 90.0, 3.0, 90.0),
        )
        ingest_source(conn, self.source, ParsedSource("O-B0075-002", records, datetime.fromisoformat("2026-12-04T00:00:00+08:00")))
        conn.close()
        history_ui.clear_history_ui_cache()

    def tearDown(self):
        history_ui.clear_history_ui_cache()
        self.temp.cleanup()

    def test_date_filter_temporal_and_field_completeness_and_circular_mean(self):
        result = history_ui.get_history_analysis("2026-12-01", "2026-12-01", self.db)
        self.assertEqual(result["observed_count"], 2)
        self.assertEqual(result["expected_slots"], 24)
        self.assertAlmostEqual(result["time_completeness_pct"], 200 / 24)
        summary = result["summary"]
        self.assertEqual(summary["wave_height_m"]["valid"], 1)
        self.assertEqual(summary["wave_height_m"]["missing"], 1)
        self.assertEqual(summary["wave_height_m"]["mean"], 0.5)
        self.assertAlmostEqual(summary["wave_direction_deg"]["mean"], 0.0, places=8)
        self.assertAlmostEqual(summary["wind_direction_deg"]["mean"], 0.0, places=8)

    def test_daily_statistics_and_rose_sums_use_valid_direction_denominators(self):
        result = history_ui.get_history_analysis("2026-12-01", "2026-12-01", self.db)
        self.assertEqual(len(result["daily"]), 1)
        self.assertEqual(result["daily"][0]["observations"], 2)
        self.assertEqual(sum(result["wave_rose"].values()), 2)
        self.assertEqual(sum(result["wind_rose"].values()), 2)
        self.assertEqual(result["wave_rose"], {"N": 2})
        self.assertEqual(result["wind_rose"], {"N": 2})

    def test_empty_date_range_and_missing_database_are_explicit(self):
        empty = history_ui.get_history_analysis("2026-12-02", "2026-12-02", self.db)
        self.assertTrue(empty["available"])
        self.assertEqual(empty["observed_count"], 0)
        self.assertEqual(empty["expected_slots"], 24)
        self.assertEqual(empty["time_completeness_pct"], 0)
        self.assertEqual(empty["wave_rose"], {})
        missing = history_ui.get_history_coverage(self.root / "missing.duckdb")
        self.assertFalse(missing["available"])
        self.assertIn("尚未部署", missing["error"])
        self.assertNotIn(str(self.root), missing["error"])

    def test_cache_reuses_range_result_and_history_calls_are_api_isolated(self):
        with mock.patch("services.marine_history_ui.open_history_database", wraps=history_ui.open_history_database) as opener, \
             mock.patch("services.marine_api.get_marine_data", side_effect=AssertionError("API called")), \
             mock.patch("services.tide_api.get_tide_data", side_effect=AssertionError("API called")), \
             mock.patch("services.wave_watch_api.get_wave_watch_data", side_effect=AssertionError("API called")):
            first = history_ui.get_history_analysis("2026-12-01", "2026-12-01", self.db)
            second = history_ui.get_history_analysis("2026-12-01", "2026-12-01", self.db)
        self.assertIs(first, second)
        self.assertEqual(opener.call_count, 2)  # 一次取得期間界線、一次載入選定日期；第二次呼叫命中快取。

    def test_missing_values_break_time_series_and_rose_lists_all_sectors(self):
        chart = history_ui._line_chart_svg([
            {"observed_at": datetime.fromisoformat("2026-12-01T00:00:00+08:00"), "wave_height_m": 0.5},
            {"observed_at": datetime.fromisoformat("2026-12-01T01:00:00+08:00"), "wave_height_m": None},
            {"observed_at": datetime.fromisoformat("2026-12-01T02:00:00+08:00"), "wave_height_m": 0.8},
        ], "wave_height_m", "浪高", "m")
        self.assertEqual(chart.count("<circle cx="), 2)
        self.assertNotIn("<path d=", chart)
        empty_rose = history_ui._rose_svg({}, "波向")
        self.assertIn("沒有有效方向資料", empty_rose)
        rose = history_ui._rose_svg({"N": 2}, "波向")
        self.assertTrue(all(f">{sector}</text>" in rose for sector in history_ui.SECTORS))

    def test_app_has_sixth_history_tab_without_replacing_existing_navigation(self):
        source = (Path(__file__).resolve().parents[1] / "app.py").read_text(encoding="utf-8")
        for label in ("即時監測", "海岸遊憩地圖", "潮汐預報", "長浪監測", "空間分析", "歷史海象分析"):
            self.assertIn(label, source)
        self.assertIn("HistoryTab()", source)


if __name__ == "__main__":
    unittest.main(verbosity=2)
