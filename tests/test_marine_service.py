import threading
import time
import unittest
from unittest import mock

from services import marine_api


class MarineServiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # 小型結構測試夾具；不是真實觀測資料，也不提供給 Web App 顯示。
        cls.payload = {
            "Success": "true",
            "Records": {"SeaSurfaceObs": {"Location": [{
                "Station": {"StationID": "46714D"},
                "StationObsTimes": {"StationObsTime": [
                    {"DateTime": "2026-01-01T09:00:00+08:00", "WeatherElements": {}},
                    {"DateTime": "2026-01-01T10:00:00+08:00", "WeatherElements": {
                        "WaveHeight": "None", "WavePeriod": "-", "WaveDirection": None,
                        "PrimaryAnemometer": {"WindSpeed": "", "WindDirection": "--"},
                        "SeaTemperature": "null",
                    }},
                ]},
            }] }},
        }

    def setUp(self):
        marine_api.reset_for_test()

    def test_parse_latest_fixture_and_missing_values(self):
        result = marine_api.parse_response(self.payload)
        self.assertEqual(result["station_id"], "46714D")
        self.assertEqual(result["observed_at"], "2026-01-01T10:00:00+08:00")
        for name in ("wave_height_m", "wave_period_s", "wave_direction_deg", "wind_speed_ms", "wind_direction_deg", "sea_temperature_c"):
            self.assertIsNone(result[name])

    def test_success_string_and_lowercase_envelope_keys(self):
        payload = {"success": "true", "records": self.payload["Records"]}
        result = marine_api.parse_response(payload)
        self.assertEqual(result["station_id"], "46714D")

    def test_cache_shared_and_manual_force(self):
        calls = []
        provider = lambda: calls.append(1) or {"station_id": "46714D", "observed_at": "t"}
        first = marine_api.get_marine_data(fetcher=provider)
        second = marine_api.get_marine_data(fetcher=provider)
        self.assertEqual(len(calls), 1)
        self.assertFalse(first["stale"])
        self.assertTrue(second["from_cache"])
        marine_api.get_marine_data(force_refresh=True, fetcher=provider)
        self.assertEqual(len(calls), 2)

    def test_ttl_expiry_and_failure_retry_backoff(self):
        calls = []
        provider = lambda: calls.append(1) or {"station_id": "46714D"}
        marine_api.get_marine_data(fetcher=provider)
        with mock.patch.object(marine_api.time, "monotonic", return_value=marine_api._cache["cached_monotonic"] + 901):
            marine_api.get_marine_data(fetcher=lambda: (_ for _ in ()).throw(OSError("offline")))
            failed_attempts = marine_api.cache_status()["counts"]["attempts"]
            marine_api.get_marine_data(fetcher=provider)
            self.assertEqual(marine_api.cache_status()["counts"]["attempts"], failed_attempts)
            self.assertEqual(len(calls), 1)

    def test_concurrent_requests_single_flight(self):
        calls = []
        barrier = threading.Barrier(5)
        def provider():
            calls.append(1)
            time.sleep(0.05)
            return {"station_id": "46714D"}
        def worker():
            barrier.wait()
            marine_api.get_marine_data(fetcher=provider)
        threads = [threading.Thread(target=worker) for _ in range(5)]
        for thread in threads: thread.start()
        for thread in threads: thread.join()
        self.assertEqual(len(calls), 1)

    def test_failure_preserves_stale_data(self):
        marine_api.get_marine_data(fetcher=lambda: {"wave_height_m": 0.7})
        result = marine_api.get_marine_data(force_refresh=True, fetcher=lambda: (_ for _ in ()).throw(OSError("offline")))
        self.assertTrue(result["stale"])
        self.assertEqual(result["data"]["wave_height_m"], 0.7)
        self.assertIn("offline", result["last_error"])


if __name__ == "__main__":
    unittest.main()
