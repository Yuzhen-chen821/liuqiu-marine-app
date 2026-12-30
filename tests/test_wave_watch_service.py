"""TDX Wave Watch service tests; payloads are parser fixtures, not live data."""
import gzip
import io
import threading
import time
import unittest
import zipfile
from unittest import mock

from services import marine_api, tide_api, wave_watch_api as wave_api


def make_archive(name="小琉球浮標", coordinate="120.3778,22.3169, 0", description=None):
    description = description or (
        "<div><b>小琉球浮標</b><br>過去8小時<br>最大示性浪高 0.6 公尺<br>"
        "週期 7.5 秒<br>低於長浪警戒<br>長浪標準：週期8秒及浪高1.5公尺<br>"
        "更新時間：12月25日16時00分</div>"
    )
    kml = f'''<?xml version="1.0" encoding="UTF-8"?>
    <kml xmlns="http://earth.google.com/kml/2.0"><Document><name>fixture</name>
      <Placemark><name>{name}</name><description><![CDATA[{description}]]></description><styleUrl>#OK</styleUrl>
        <Point><coordinates>{coordinate}</coordinates></Point>
      </Placemark>
    </Document></kml>'''.encode("utf-8")
    kmz_buffer = io.BytesIO()
    with zipfile.ZipFile(kmz_buffer, "w", zipfile.ZIP_DEFLATED) as kmz:
        kmz.writestr("waveWatch.kml", kml)
        kmz.writestr("image/unused.png", b"not parsed")
    outer_buffer = io.BytesIO()
    with zipfile.ZipFile(outer_buffer, "w", zipfile.ZIP_DEFLATED) as outer:
        outer.writestr("2026-12-25-wave_watch.kmz", kmz_buffer.getvalue())
    return outer_buffer.getvalue()


class WaveWatchServiceTests(unittest.TestCase):
    def setUp(self):
        wave_api.reset_for_test()

    def tearDown(self):
        wave_api.reset_for_test()

    def parsed_fixture(self):
        return wave_api.parse_archive(make_archive())

    def _mock_http_response(self, body, content_encoding=None):
        response = mock.MagicMock()
        response.status = 200
        response.headers = ({"Content-Encoding": content_encoding} if content_encoding else {})
        response.read.return_value = body
        response.__enter__.return_value = response
        return response

    def test_formal_http_path_requests_and_decodes_gzip_once(self):
        archive = make_archive()
        response = self._mock_http_response(gzip.compress(archive), "gzip")
        with mock.patch.dict("os.environ", {"TDX_WAVE_WATCH_URL": wave_api.API_URL_DEFAULT}), \
                mock.patch.object(wave_api.urllib.request, "urlopen", return_value=response) as urlopen:
            decoded = wave_api._request_archive("test-token")

        request = urlopen.call_args.args[0]
        self.assertEqual(request.get_header("Accept-encoding"), "gzip")
        self.assertEqual(decoded, archive)
        self.assertTrue(decoded.startswith(b"PK"))

    def test_formal_http_path_keeps_uncompressed_zip_when_gzip_header_was_predecoded(self):
        # Simulates a client layer that already removed HTTP gzip but kept the header.
        archive = make_archive()
        response = self._mock_http_response(archive, "gzip")
        with mock.patch.dict("os.environ", {"TDX_WAVE_WATCH_URL": wave_api.API_URL_DEFAULT}), \
                mock.patch.object(wave_api.urllib.request, "urlopen", return_value=response):
            decoded = wave_api._request_archive("test-token")

        self.assertEqual(decoded, archive)

    def test_formal_http_path_keeps_uncompressed_zip_without_encoding_header(self):
        archive = make_archive()
        response = self._mock_http_response(archive)
        with mock.patch.dict("os.environ", {"TDX_WAVE_WATCH_URL": wave_api.API_URL_DEFAULT}), \
                mock.patch.object(wave_api.urllib.request, "urlopen", return_value=response):
            decoded = wave_api._request_archive("test-token")

        self.assertEqual(decoded, archive)

    def test_http_gzip_decoder_rejects_double_gzip(self):
        nested = gzip.compress(gzip.compress(make_archive()))
        with self.assertRaisesRegex(RuntimeError, "多層 gzip"):
            wave_api.decode_http_body(nested, "gzip")

    def test_http_gzip_decoder_rejects_corrupt_gzip(self):
        with self.assertRaisesRegex(RuntimeError, "gzip 解碼失敗"):
            wave_api.decode_http_body(b"\x1f\x8bnot-a-valid-stream", "gzip")

    def test_zip_kmz_kml_to_geojson_and_monitoring_attributes(self):
        data = self.parsed_fixture()
        geojson = data["geojson"]
        self.assertEqual(geojson["type"], "FeatureCollection")
        self.assertEqual(geojson["raw_placemark_count"], 1)
        self.assertEqual(geojson["successful_placemark_count"], 1)
        self.assertEqual(geojson["failed_placemark_count"], 0)
        self.assertEqual(data["geometry_types"], {"Point": 1})
        self.assertEqual(data["liuqiu_match_count"], 1)
        liuqiu = data["liuqiu_monitoring"]
        self.assertEqual(liuqiu["name"], "小琉球浮標")
        self.assertEqual(liuqiu["station_code"], "46714D")
        self.assertFalse(liuqiu["station_code_is_original_tdx_property"])
        self.assertTrue(liuqiu["coordinate_match"])
        self.assertEqual([liuqiu["longitude"], liuqiu["latitude"]], [120.3778, 22.3169])
        self.assertEqual(liuqiu["monitoring_period_text"], "過去8小時")
        self.assertEqual(liuqiu["maximum_significant_wave_height_m"], 0.6)
        self.assertEqual(liuqiu["period_s"], 7.5)
        self.assertEqual(liuqiu["raw_status_text"], "低於長浪警戒")
        self.assertEqual(liuqiu["raw_update_time"], "更新時間：12月25日16時00分")
        self.assertIn("<div>", liuqiu["raw_properties"]["description"])
        self.assertNotIn("<div>", liuqiu["description_text"])

    def test_real_coordinate_comma_whitespace_and_original_values(self):
        matsu = wave_api.parse_kml_coordinates("120.5086,26.3525, 0")
        dongsha = wave_api.parse_kml_coordinates("118.8515,21.0781, 0")
        self.assertEqual(matsu, [[120.5086, 26.3525, 0.0]])
        self.assertEqual(dongsha, [[118.8515, 21.0781, 0.0]])

    def test_unmatched_target_is_missing_not_no_warning(self):
        data = wave_api.parse_archive(make_archive(name="馬祖浮標", coordinate="120,22, 0"))
        self.assertEqual(data["liuqiu_match_count"], 0)
        self.assertIsNone(data["liuqiu_monitoring"])

    def test_token_cache_and_expiration_refresh(self):
        now = [100.0]
        token_calls = []
        fetch = lambda: token_calls.append(1) or ("test-token", 100)
        with mock.patch.object(wave_api.time, "monotonic", side_effect=lambda: now[0]):
            self.assertEqual(wave_api.get_access_token(fetch), "test-token")
            now[0] += 20
            self.assertEqual(wave_api.get_access_token(fetch), "test-token")
            self.assertEqual(len(token_calls), 1)
            now[0] += 71
            self.assertEqual(wave_api.get_access_token(fetch), "test-token")
            self.assertEqual(len(token_calls), 2)
        status = wave_api.cache_status()
        self.assertEqual(status["counts"]["token_attempts"], 2)
        self.assertEqual(status["counts"]["token_cache_hits"], 1)

    def test_concurrent_token_requests_share_one_token_fetch(self):
        calls = []
        barrier = threading.Barrier(5)

        def fetch():
            calls.append(1)
            time.sleep(0.04)
            return "shared-token", 86400

        def worker():
            barrier.wait()
            self.assertEqual(wave_api.get_access_token(fetch), "shared-token")

        threads = [threading.Thread(target=worker) for _ in range(5)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(len(calls), 1)

    def test_wave_ttl_and_failure_preserves_stale_data(self):
        now = [500.0]
        calls = []
        fetch = lambda: calls.append(1) or self.parsed_fixture()
        with mock.patch.object(wave_api.time, "monotonic", side_effect=lambda: now[0]):
            first = wave_api.get_wave_watch_data(fetcher=fetch)
            cached = wave_api.get_wave_watch_data(fetcher=fetch)
            self.assertFalse(first["stale"])
            self.assertTrue(cached["from_cache"])
            self.assertEqual(len(calls), 1)
            now[0] += wave_api.TTL_SECONDS + 1
            refreshed = wave_api.get_wave_watch_data(fetcher=fetch)
            self.assertFalse(refreshed["stale"])
            self.assertEqual(len(calls), 2)
            now[0] += wave_api.TTL_SECONDS + 1
            stale = wave_api.get_wave_watch_data(force_refresh=True, fetcher=lambda: (_ for _ in ()).throw(OSError("network")))
        self.assertTrue(stale["stale"])
        self.assertEqual(stale["data"]["liuqiu_monitoring"]["period_s"], 7.5)
        self.assertEqual(stale["last_error"], "OSError")

    def test_concurrent_requests_share_one_fetch(self):
        calls = []
        barrier = threading.Barrier(6)

        def fetch():
            calls.append(1)
            time.sleep(0.05)
            return self.parsed_fixture()

        def worker():
            barrier.wait()
            wave_api.get_wave_watch_data(force_refresh=True, fetcher=fetch)

        threads = [threading.Thread(target=worker) for _ in range(6)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(len(calls), 1)
        self.assertEqual(wave_api.cache_status()["counts"]["api_attempts"], 1)

    def test_wave_updates_do_not_touch_marine_or_tide_caches(self):
        marine_api.reset_for_test()
        tide_api.reset_for_test()
        marine_before = marine_api.cache_status()["counts"].copy()
        tide_before = tide_api.cache_status()["counts"].copy()
        wave_api.get_wave_watch_data(fetcher=self.parsed_fixture)
        self.assertEqual(marine_api.cache_status()["counts"], marine_before)
        self.assertEqual(tide_api.cache_status()["counts"], tide_before)

        wave_before = wave_api.cache_status()["counts"].copy()
        marine_api.get_marine_data(fetcher=lambda: {"wave_height_m": 1.0})
        tide_api.get_tide_data(fetcher=lambda: {"events": []})
        self.assertEqual(wave_api.cache_status()["counts"], wave_before)

    def test_missing_credentials_returns_status_without_token_leak(self):
        with mock.patch.dict("os.environ", {"TDX_WAVE_WATCH_URL": wave_api.API_URL_DEFAULT}, clear=True):
            result = wave_api.get_wave_watch_data(force_refresh=True)
        self.assertIsNone(result["data"])
        self.assertIn("尚未設定 TDX_CLIENT_ID", result["last_error"])
        self.assertNotIn("test-token", json_text(result).casefold())
        self.assertNotIn("client-secret-value", json_text(result).casefold())
        self.assertEqual(result["counts"]["token_attempts"], 1)
        self.assertEqual(result["counts"]["token_http_attempts"], 0)
        self.assertEqual(result["counts"]["api_request_attempts"], 0)
        self.assertEqual(result["counts"]["api_http_responses"], 0)


def json_text(value):
    import json
    return json.dumps(value, ensure_ascii=True)


if __name__ == "__main__":
    unittest.main()
