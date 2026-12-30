import tempfile
import unittest
from pathlib import Path
import os
import json
from unittest import mock

from services import data_mode


class DataModeTests(unittest.TestCase):
    def tearDown(self):
        data_mode.clear_snapshot_cache()

    def test_snapshot_mode_never_calls_live_data_or_token_routes(self):
        with tempfile.TemporaryDirectory() as directory, \
             mock.patch.object(data_mode.marine_api, "get_marine_data", side_effect=AssertionError("CWA called")) as marine, \
             mock.patch.object(data_mode.tide_api, "get_tide_data", side_effect=AssertionError("CWA tide called")) as tide, \
             mock.patch.object(data_mode.wave_watch_api, "get_wave_watch_data", side_effect=AssertionError("TDX called")) as wave, \
             mock.patch.object(data_mode.wave_watch_api, "get_access_token", side_effect=AssertionError("TDX token called")) as token:
            bundle = data_mode.get_bundle(data_mode.SNAPSHOT_MODE, snapshot_root=directory)

        self.assertEqual(set(bundle), set(data_mode.DATASETS))
        self.assertTrue(all(item["mode"] == data_mode.SNAPSHOT_MODE for item in bundle.values()))
        self.assertTrue(all(item["snapshot_available"] is False for item in bundle.values()))
        self.assertTrue(all(item["counts"]["attempts"] == 0 for item in bundle.values()))
        marine.assert_not_called()
        tide.assert_not_called()
        wave.assert_not_called()
        token.assert_not_called()

    def test_snapshot_mode_all_six_pages_loads_deployed_data_without_any_api(self):
        """All six page routes stay offline in Snapshot mode, with no fallback."""
        loaded = []
        def snapshot_loader(dataset, root=None, reload=False):
            loaded.append(dataset)
            return {"mode": data_mode.SNAPSHOT_MODE, "snapshot_available": True,
                    "counts": {"api_request_attempts": 0, "token_attempts": 0}}
        with mock.patch.object(data_mode, "load_snapshot", side_effect=snapshot_loader), \
             mock.patch.object(data_mode.marine_api, "get_marine_data", side_effect=AssertionError("CWA marine called")) as marine, \
             mock.patch.object(data_mode.tide_api, "get_tide_data", side_effect=AssertionError("CWA tide called")) as tide_api, \
             mock.patch.object(data_mode.wave_watch_api, "get_wave_watch_data", side_effect=AssertionError("TDX data called")) as wave_api, \
             mock.patch.object(data_mode.wave_watch_api, "get_access_token", side_effect=AssertionError("TDX token called")) as token:
            for tab_index in range(6):
                result = data_mode.get_page_bundle(data_mode.SNAPSHOT_MODE, tab_index)
                self.assertEqual(set(result), set(data_mode.datasets_for_tab(tab_index)))
                self.assertTrue(all(item["mode"] == data_mode.SNAPSHOT_MODE for item in result.values()))
                self.assertTrue(all(item["snapshot_available"] for item in result.values()))
                self.assertTrue(all(item["counts"]["api_request_attempts"] == 0 for item in result.values()))
                self.assertTrue(all(item["counts"]["token_attempts"] == 0 for item in result.values()))
            self.assertEqual(loaded, [dataset for page in range(6) for dataset in data_mode.datasets_for_tab(page)])
            marine.assert_not_called()
            tide_api.assert_not_called()
            wave_api.assert_not_called()
            token.assert_not_called()

    def test_live_mode_delegates_to_existing_shared_ttl_services(self):
        marine_result = {"data": {"station_id": "46714D"}}
        tide_result = {"data": {"location_id": "10013220"}}
        wave_result = {"data": {"liuqiu_monitoring": {"name": "小琉球浮標"}}}
        with mock.patch.object(data_mode.marine_api, "get_marine_data", return_value=marine_result) as marine, \
             mock.patch.object(data_mode.tide_api, "get_tide_data", return_value=tide_result) as tide, \
             mock.patch.object(data_mode.wave_watch_api, "get_wave_watch_data", return_value=wave_result) as wave:
            bundle = data_mode.get_bundle(data_mode.LIVE_MODE)

        self.assertIs(bundle["marine"], marine_result)
        self.assertIs(bundle["tide"], tide_result)
        self.assertIs(bundle["wave_watch"], wave_result)
        marine.assert_called_once_with(force_refresh=False)
        tide.assert_called_once_with(force_refresh=False)
        wave.assert_called_once_with(force_refresh=False)

    def test_snapshot_mode_invalid_dataset_does_not_fall_through_to_live(self):
        with self.assertRaises(ValueError):
            data_mode.get_dataset(data_mode.SNAPSHOT_MODE, "unknown")

    def test_snapshot_loader_accepts_canonical_deployment_filename(self):
        payload = {"Success": True, "Records": {"SeaSurfaceObs": {"Location": [{
            "Station": {"StationID": "46714D"},
            "StationObsTimes": {"StationObsTime": [{"DateTime": "2026-12-01T00:00:00+08:00",
                "WeatherElements": {"WaveHeight": "0.5"}}]},
        }]}}}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "marine_46714d.json").write_text(json.dumps(payload), encoding="utf-8")
            result = data_mode.load_snapshot("marine", root=root)
        self.assertTrue(result["snapshot_available"])
        self.assertEqual(result["data"]["station_id"], "46714D")
        self.assertEqual(result["data"]["wave_height_m"], 0.5)

    def test_snapshot_uses_manifest_retrieved_at_separately_from_file_mtime(self):
        payload = {"Success": True, "Records": {"SeaSurfaceObs": {"Location": [{
            "Station": {"StationID": "46714D"},
            "StationObsTimes": {"StationObsTime": [{"DateTime": "2026-12-01T00:00:00+08:00",
                "WeatherElements": {"WaveHeight": "0.5"}}]},
        }]}}}
        retrieved_at = "2026-12-01T01:23:45+08:00"
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "marine_46714d.json").write_text(json.dumps(payload), encoding="utf-8")
            (root / "deployment_manifest.json").write_text(json.dumps({
                "schema_version": 1,
                "datasets": {"marine": {"retrieved_at": retrieved_at}},
            }), encoding="utf-8")
            result = data_mode.load_snapshot("marine", root=root)

        self.assertEqual(result["snapshot_retrieved_at"], retrieved_at)
        self.assertEqual(result["snapshot_time_source"], "manifest.retrieved_at")
        self.assertIsNotNone(result["snapshot_file_modified_at"])
        self.assertEqual(result["snapshot_file_time"], result["snapshot_file_modified_at"])

    def test_snapshot_without_manifest_does_not_call_file_mtime_retrieval_time(self):
        payload = {"Success": True, "Records": {"SeaSurfaceObs": {"Location": [{
            "Station": {"StationID": "46714D"},
            "StationObsTimes": {"StationObsTime": [{"DateTime": "2026-12-01T00:00:00+08:00",
                "WeatherElements": {"WaveHeight": "0.5"}}]},
        }]}}}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "marine_46714d.json").write_text(json.dumps(payload), encoding="utf-8")
            result = data_mode.load_snapshot("marine", root=root)

        self.assertIsNone(result["snapshot_retrieved_at"])
        self.assertEqual(result["snapshot_time_source"], "file_mtime_only")
        self.assertIsNotNone(result["snapshot_file_modified_at"])

    def test_live_mode_rejects_unknown_mode(self):
        with self.assertRaises(ValueError):
            data_mode.get_dataset("other", "marine")

    def test_environment_default_uses_snapshot_unless_explicitly_live(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(data_mode.default_mode(), data_mode.SNAPSHOT_MODE)
            self.assertFalse(data_mode.has_invalid_environment_mode())
        with mock.patch.dict(os.environ, {"MARINE_DATA_MODE": "LiVe"}, clear=True):
            self.assertEqual(data_mode.default_mode(), data_mode.LIVE_MODE)
            self.assertFalse(data_mode.has_invalid_environment_mode())
        with mock.patch.dict(os.environ, {"MARINE_DATA_MODE": "other"}, clear=True):
            self.assertEqual(data_mode.default_mode(), data_mode.SNAPSHOT_MODE)
            self.assertTrue(data_mode.has_invalid_environment_mode())

    def test_page_bundle_uses_only_visible_page_sources(self):
        with mock.patch.object(data_mode.marine_api, "get_marine_data", return_value={"data": "marine"}) as marine, \
             mock.patch.object(data_mode.tide_api, "get_tide_data", return_value={"data": "tide"}) as tide, \
             mock.patch.object(data_mode.wave_watch_api, "get_wave_watch_data", return_value={"data": "wave"}) as wave:
            result = data_mode.get_page_bundle(data_mode.LIVE_MODE, 3)
            self.assertEqual(set(result), {"wave_watch"})
            marine.assert_not_called()
            tide.assert_not_called()
            wave.assert_called_once_with(force_refresh=False)

            history_result = data_mode.get_page_bundle(data_mode.LIVE_MODE, 5)
            self.assertEqual(history_result, {})
            wave.assert_called_once_with(force_refresh=False)

    def test_page_routing_only_requests_datasets_needed_by_visible_page(self):
        self.assertEqual(data_mode.datasets_for_tab(0), ("marine", "tide", "wave_watch"))
        self.assertEqual(data_mode.datasets_for_tab(1), ("marine", "wave_watch"))
        self.assertEqual(data_mode.datasets_for_tab(2), ("tide",))
        self.assertEqual(data_mode.datasets_for_tab(3), ("wave_watch",))
        self.assertEqual(data_mode.datasets_for_tab(4), ("marine",))
        self.assertEqual(data_mode.datasets_for_tab(5), ())


if __name__ == "__main__":
    unittest.main()
