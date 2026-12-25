import unittest
from datetime import datetime, timezone

from shapely.geometry import LineString, Polygon

from services import marine_api, wave_orientation


class BearingTests(unittest.TestCase):
    def test_zero_and_360_are_equivalent(self):
        self.assertEqual(wave_orientation.normalize_bearing(0), 0)
        self.assertEqual(wave_orientation.normalize_bearing(360), 0)
        self.assertEqual(wave_orientation.angular_difference_deg(0, 360), 0)

    def test_wraparound_uses_shortest_angle(self):
        self.assertAlmostEqual(wave_orientation.angular_difference_deg(359, 1), 2)

    def test_opposite_directions_are_180_degrees(self):
        self.assertEqual(wave_orientation.angular_difference_deg(0, 180), 180)

    def test_missing_and_invalid_values_remain_missing(self):
        for value in (None, "", "--", float("nan"), -1, 361, True):
            self.assertIsNone(wave_orientation.normalize_bearing(value))
        self.assertIsNone(wave_orientation.angular_difference_deg(None, 90))
        result = wave_orientation.analyze_wave_orientation(None, 100)
        self.assertEqual(len(result["rows"]), 6)
        self.assertTrue(all(row["angular_difference_deg"] is None for row in result["rows"]))
        self.assertTrue(all(row["geometry_blocked"] is None for row in result["rows"]))


class RayIntersectionTests(unittest.TestCase):
    def setUp(self):
        self.land = Polygon([(0, 0), (100, 0), (100, 100), (0, 100)])

    def test_crossing_deep_through_interior_is_blocked(self):
        ray = LineString([(-10, 50), (110, 50)])
        blocked, length = wave_orientation.ray_intersects_land_interior(
            ray, self.land, tolerance_m=5, minimum_crossing_m=10
        )
        self.assertTrue(blocked)
        self.assertAlmostEqual(length, 90)

    def test_tangent_to_boundary_is_not_blocked(self):
        ray = LineString([(-10, 0), (110, 0)])
        blocked, length = wave_orientation.ray_intersects_land_interior(
            ray, self.land, tolerance_m=5, minimum_crossing_m=10
        )
        self.assertFalse(blocked)
        self.assertEqual(length, 0)

    def test_boundary_touch_only_is_not_blocked(self):
        ray = LineString([(-10, -10), (0, 0)])
        blocked, length = wave_orientation.ray_intersects_land_interior(
            ray, self.land, tolerance_m=5, minimum_crossing_m=10
        )
        self.assertFalse(blocked)
        self.assertEqual(length, 0)

    def test_short_interior_crossing_below_threshold_is_not_blocked(self):
        ray = LineString([(-10, 50), (10, 50)])
        blocked, length = wave_orientation.ray_intersects_land_interior(
            ray, self.land, tolerance_m=5, minimum_crossing_m=10
        )
        self.assertFalse(blocked)
        self.assertAlmostEqual(length, 5)


class OrientationIntegrationTests(unittest.TestCase):
    def test_three_scales_return_six_rows_and_sorted_angles(self):
        for scale in wave_orientation.SCALES_M:
            result = wave_orientation.analyze_wave_orientation(180, scale)
            self.assertEqual(len(result["rows"]), 6)
            values = [row["angular_difference_deg"] for row in result["rows"]]
            self.assertEqual(values, sorted(values))

    def test_orientation_and_wave_direction_layers_have_arrowhead_geometries(self):
        result = wave_orientation.analyze_wave_orientation(90, 100)
        points, normals = wave_orientation.coastal_orientation_feature_collections(result)
        wave = wave_orientation.direction_feature_collection(120.37, 22.31, 90, mode="simulation")
        self.assertEqual(points["type"], "FeatureCollection")
        self.assertEqual(len(points["features"]), 6)
        self.assertEqual(len(normals["features"]), 6)
        self.assertEqual(normals["features"][0]["geometry"]["type"], "MultiLineString")
        self.assertEqual(len(normals["features"][0]["geometry"]["coordinates"]), 3)
        self.assertEqual(wave["features"][0]["geometry"]["type"], "MultiLineString")
        self.assertEqual(wave["features"][0]["properties"]["mode"], "simulation")

    def test_cached_stale_observation_is_labelled_expired(self):
        result = wave_orientation.marine_snapshot_direction({
            "data": {"wave_direction_deg": 270, "observed_at": "2026-12-24T23:00:00+08:00"},
            "last_successful_fetch_at": "2026-12-24T20:00:00+00:00",
            "stale": False,
        }, now=datetime(2026, 12, 24, 21, 0, tzinfo=timezone.utc), ttl_seconds=900)
        self.assertTrue(result["stale"])
        self.assertIn("過期", result["status"])
        self.assertEqual(result["direction_deg"], 270)

    def test_reading_snapshot_and_recalculating_does_not_call_api(self):
        before = marine_api.cache_status()["counts"].copy()
        snapshot = {
            "data": {"wave_direction_deg": 180, "wave_direction_text": "S",
                     "observed_at": "2026-12-24T23:00:00+08:00"},
            "stale": False,
            "last_successful_fetch_at": datetime.now(timezone.utc).isoformat(),
        }
        parsed = wave_orientation.marine_snapshot_direction(snapshot)
        wave_orientation.analyze_wave_orientation(parsed["direction_deg"], 50)
        wave_orientation.analyze_wave_orientation(0, 200)
        after = marine_api.cache_status()["counts"]
        self.assertEqual(before, after)
        self.assertEqual(parsed["direction_deg"], 180)


if __name__ == "__main__":
    unittest.main()
