"""V3.0 static GIS distance and buffer analysis tests."""
import json
import tempfile
import unittest
from pathlib import Path

from shapely.geometry import Point

from services import marine_api, spatial_analysis, tide_api, wave_watch_api


class SpatialAnalysisTests(unittest.TestCase):
    def test_real_six_attractions_distance_sorted_and_membership(self):
        result = spatial_analysis.analyze_spatial_data()
        rows = result["rows"]
        self.assertEqual(result["source_crs"], "EPSG:4326")
        self.assertEqual(result["station_source_crs"], "EPSG:4326")
        self.assertEqual(result["analysis_crs"], "EPSG:3826")
        self.assertEqual(result["station_code"], "46714D")
        self.assertEqual(result["summary"]["attraction_count"], 6)
        self.assertEqual(len(rows), 6)
        self.assertEqual([row["distance_m"] for row in rows], sorted(row["distance_m"] for row in rows))
        self.assertEqual(result["summary"]["within_1km_count"], 0)
        self.assertEqual(result["summary"]["within_2km_count"], 2)
        self.assertEqual(result["summary"]["within_3km_count"], 3)
        self.assertEqual(rows[0]["name"], "厚石裙礁")
        self.assertAlmostEqual(rows[0]["distance_m"], 1824.309, places=2)
        self.assertAlmostEqual(rows[-1]["distance_m"], 4298.787, places=2)

    def test_buffer_boundaries_are_inclusive(self):
        buffer = Point(0, 0).buffer(1000, quad_segs=spatial_analysis.BUFFER_QUAD_SEGS)
        self.assertTrue(spatial_analysis.point_in_buffer(buffer, Point(1000, 0)))
        self.assertFalse(spatial_analysis.point_in_buffer(buffer, Point(1000.01, 0)))
        self.assertEqual(spatial_analysis._exclusive_band(1000), "0–1 km（含 1 km 邊界）")
        self.assertEqual(spatial_analysis._exclusive_band(2000), ">1–2 km（含 2 km 邊界）")
        self.assertEqual(spatial_analysis._exclusive_band(3000), ">2–3 km（含 3 km 邊界）")

    def test_outputs_are_rfc7946_wgs84_and_include_three_buffers(self):
        result = spatial_analysis.analyze_spatial_data()
        self.assertEqual(len(result["buffers"]["features"]), 3)
        self.assertEqual({feature["properties"]["radius_m"] for feature in result["buffers"]["features"]}, {1000, 2000, 3000})
        self.assertEqual(len(result["distance_lines"]["features"]), 6)
        for collection in (result["buffers"], result["distance_lines"]):
            self.assertNotIn("crs", collection)
            self.assertEqual(collection["type"], "FeatureCollection")
        coordinates = result["distance_lines"]["features"][0]["geometry"]["coordinates"]
        for lon, lat, *_ in coordinates:
            self.assertGreaterEqual(lon, -180)
            self.assertLessEqual(lon, 180)
            self.assertGreaterEqual(lat, -90)
            self.assertLessEqual(lat, 90)

    def test_outputs_write_csv_and_geojson_without_changing_inputs(self):
        attractions_before = (spatial_analysis.DATA_DIR / "attractions.geojson").read_bytes()
        stations_before = (spatial_analysis.DATA_DIR / "stations.geojson").read_bytes()
        result = spatial_analysis.analyze_spatial_data()
        with tempfile.TemporaryDirectory() as directory:
            output_dir = spatial_analysis.write_analysis_outputs(result, directory)
            csv_path = output_dir / "attraction_buoy_distances.csv"
            self.assertTrue(csv_path.read_bytes().startswith(b"\xef\xbb\xbf"))
            lines = json.loads((output_dir / "attraction_buoy_distance_lines.geojson").read_text(encoding="utf-8"))
            buffers = json.loads((output_dir / "buoy_buffers_1_2_3km.geojson").read_text(encoding="utf-8"))
            self.assertEqual(len(lines["features"]), 6)
            self.assertEqual(len(buffers["features"]), 3)
        self.assertEqual((spatial_analysis.DATA_DIR / "attractions.geojson").read_bytes(), attractions_before)
        self.assertEqual((spatial_analysis.DATA_DIR / "stations.geojson").read_bytes(), stations_before)

    def test_analysis_does_not_trigger_any_api_service(self):
        before = {
            "marine": marine_api.cache_status()["counts"].copy(),
            "tide": tide_api.cache_status()["counts"].copy(),
            "wave": wave_watch_api.cache_status()["counts"].copy(),
        }
        spatial_analysis.analyze_spatial_data()
        after = {
            "marine": marine_api.cache_status()["counts"].copy(),
            "tide": tide_api.cache_status()["counts"].copy(),
            "wave": wave_watch_api.cache_status()["counts"].copy(),
        }
        self.assertEqual(after, before)


if __name__ == "__main__":
    unittest.main()
