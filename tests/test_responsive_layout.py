from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
import unittest

import app
from services import marine_history_ui as history_ui


ROOT = Path(__file__).resolve().parents[1]


class ResponsiveLayoutTests(unittest.TestCase):
    def test_mobile_css_uses_two_column_navigation_and_single_column_content(self):
        source = (ROOT / "app.py").read_text(encoding="utf-8")
        self.assertIn("grid-template-columns:repeat(2,minmax(0,1fr))", source)
        self.assertIn("grid-template-columns:minmax(0,1fr)", source)
        self.assertNotRegex(source, r"overflow-x\s*:\s*hidden")
        self.assertNotIn("min-width:620px", source)
        self.assertNotIn("min-width:690px", source)
        self.assertIn("height:420px!important", source)

    def test_mobile_tide_chart_has_compact_viewbox_and_fewer_time_ticks(self):
        start = datetime.fromisoformat("2026-12-29T00:00:00+08:00")
        events = [
            {"datetime": (start + timedelta(hours=hour)).isoformat(), "height_cm": hour - 12,
             "tide": "滿潮" if hour % 2 == 0 else "乾潮"}
            for hour in range(0, 49, 6)
        ]
        desktop = app.tide_chart_svg(events, now=datetime.fromisoformat("2026-12-29T00:00:00+08:00"))
        mobile = app.tide_chart_svg(events, now=datetime.fromisoformat("2026-12-29T00:00:00+08:00"), mobile=True)
        self.assertIn("viewBox='0 0 960 300'", desktop)
        self.assertIn("viewBox='0 0 420 285'", mobile)
        self.assertIn("潮高（cm）", mobile)
        self.assertEqual(mobile.count("text-anchor='middle' font-size='10'"), 5)

    def test_mobile_history_charts_use_compact_viewboxes_and_labels(self):
        records = [
            {"observed_at": datetime.fromisoformat("2026-12-01T00:00:00+08:00"), "wave_height_m": 0.5},
            {"observed_at": datetime.fromisoformat("2026-12-01T01:00:00+08:00"), "wave_height_m": 0.8},
        ]
        chart = history_ui._line_chart_svg(records, "wave_height_m", "浪高", "m", mobile=True)
        self.assertIn('viewBox="0 0 360 245"', chart)
        self.assertIn("浪高時間序列圖", chart)
        row = {"observed_at": records[0]["observed_at"], "wave_height_m": 0.5, "wave_period_s": 5.0,
               "wave_direction_deg": 90.0, "wind_speed_ms": 2.0, "wind_direction_deg": 180.0,
               "sea_temperature_c": 26.0}
        raw_table = history_ui._raw_table([row], 0)
        self.assertIn("data-label='觀測時間（臺灣）'", raw_table)
        self.assertIn("data-label='海溫 °C'", raw_table)

    def test_mobile_coastal_cards_preserve_each_site_and_all_bins(self):
        data = history_ui.load_coastal_history_analysis("2026-12-01", "2026-12-01")
        sites = data["scales"][100]
        html = history_ui._coastal_stack_mobile_html(sites)
        self.assertEqual(html.count("class='coastal-mobile-card'"), 6)
        for site in sites:
            self.assertIn(site["attraction_name"], html)
        self.assertEqual(html.count("class='coastal-bin'"), 24)


if __name__ == "__main__":
    unittest.main()
