import threading
import time
import unittest
from copy import deepcopy
from datetime import datetime
from unittest import mock
from zoneinfo import ZoneInfo

from services import tide_api

TZ = ZoneInfo("Asia/Taipei")


def payload():
    return {
        "success": "true",
        "records": {"TideForecasts": [{"Location": {
            "LocationId": "10013220",
            "LocationName": "屏東縣琉球鄉",
            "Latitude": "22.35330",
            "Longitude": "120.38330",
            "TimePeriods": {"Daily": [
                {"Date": "2027-01-01", "Time": [
                    {"DateTime": "2027-01-01T23:40:00+08:00", "Tide": "滿潮", "TideHeights": {"AboveLocalMSL": -12}},
                    {"DateTime": "2027-01-02T00:25:00+08:00", "Tide": "乾潮", "TideHeights": {"AboveLocalMSL": "None"}},
                    {"DateTime": "2027-01-02T04:40:00+08:00", "Tide": "滿潮", "TideHeights": {"AboveLocalMSL": 31}},
                ]},
            ]},
        }}]},
    }


class TideServiceTests(unittest.TestCase):
    def setUp(self):
        tide_api.reset_for_test()

    def test_json_structure_and_location_id_filter(self):
        data = tide_api.parse_response(payload())
        self.assertEqual(data["location_id"], "10013220")
        self.assertEqual(data["location_name"], "屏東縣琉球鄉")
        self.assertEqual(len(data["events"]), 3)
        self.assertEqual(data["height_field"], "AboveLocalMSL")

    def test_next_high_low_cross_midnight_and_negative_height(self):
        data = tide_api.parse_response(payload())
        result = tide_api.upcoming_events(data, datetime(2027, 1, 1, 23, 30, tzinfo=TZ), hours=48)
        self.assertEqual(result["next_high"]["datetime"], "2027-01-01T23:40:00+08:00")
        self.assertEqual(result["next_high"]["height_cm"], -12)
        self.assertEqual(result["next_low"]["datetime"], "2027-01-02T00:25:00+08:00")
        self.assertEqual(len(result["events_48h"]), 3)
        self.assertEqual(len(result["events_24h"]), 3)

    def test_missing_height_stays_none(self):
        data = tide_api.parse_response(payload())
        self.assertIsNone(data["events"][1]["height_cm"])

    def test_repairs_mojibake_strings_in_saved_response(self):
        saved = deepcopy(payload())
        location = saved["records"]["TideForecasts"][0]["Location"]
        location["LocationName"] = "屏東縣琉球鄉".encode("utf-8").decode("latin-1")
        location["TimePeriods"]["Daily"][0]["Time"][0]["Tide"] = "滿潮".encode("utf-8").decode("latin-1")
        parsed = tide_api.parse_response(saved)
        self.assertEqual(parsed["location_name"], "屏東縣琉球鄉")
        self.assertEqual(parsed["events"][0]["tide"], "滿潮")

    def test_cache_ttl_and_failed_refresh_keeps_stale_data(self):
        calls = []
        fetcher = lambda: calls.append(1) or tide_api.parse_response(payload())
        first = tide_api.get_tide_data(fetcher=fetcher)
        tide_api.get_tide_data(fetcher=fetcher)
        self.assertEqual(len(calls), 1)
        self.assertFalse(first["stale"])
        with mock.patch.object(tide_api.time, "monotonic", return_value=tide_api._cache["cached_monotonic"] + 86401):
            stale = tide_api.get_tide_data(fetcher=lambda: (_ for _ in ()).throw(OSError("offline")))
            self.assertTrue(stale["stale"])
            self.assertEqual(len(stale["data"]["events"]), 3)

    def test_concurrent_calls_share_single_fetch_and_cache(self):
        calls = []
        barrier = threading.Barrier(5)
        def fetcher():
            calls.append(1)
            time.sleep(0.04)
            return tide_api.parse_response(payload())
        def worker():
            barrier.wait()
            tide_api.get_tide_data(fetcher=fetcher)
        workers = [threading.Thread(target=worker) for _ in range(5)]
        for worker_thread in workers:
            worker_thread.start()
        for worker_thread in workers:
            worker_thread.join()
        self.assertEqual(len(calls), 1)

    def test_repeated_view_reads_do_not_increase_api_calls(self):
        calls = []
        fetcher = lambda: calls.append(1) or tide_api.parse_response(payload())
        for _ in range(10):
            snapshot = tide_api.get_tide_data(fetcher=fetcher)
            tide_api.upcoming_events(snapshot["data"], datetime(2027, 1, 1, 23, 30, tzinfo=TZ))
        self.assertEqual(len(calls), 1)
        self.assertEqual(tide_api.cache_status()["counts"]["attempts"], 1)


if __name__ == "__main__":
    unittest.main()
