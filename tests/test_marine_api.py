"""獨立驗證 O-B0075-001；不輸出 API Key，也不執行輪詢。"""
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from services.marine_api import parse_response

RAW = ROOT / "data/raw/marine"
RAW.mkdir(parents=True, exist_ok=True)
counts = {"attempts": 0, "http_responses": 0, "successful_parses": 0, "skipped": 0}


def main():
    api_key = os.getenv("CWA_API_KEY")
    print("DATASET=O-B0075-001")
    print(f"CWA_API_KEY_SET={bool(api_key)}")
    if not api_key:
        counts["skipped"] += 1
        print("SKIPPED=missing CWA_API_KEY")
        print(f"COUNTS={counts}")
        return 2
    url = "https://opendata.cwa.gov.tw/api/v1/rest/datastore/O-B0075-001?" + urllib.parse.urlencode({"Authorization": api_key, "format": "JSON"})
    request = urllib.request.Request(url, headers={"Accept": "application/json"})
    counts["attempts"] += 1
    started = time.monotonic()
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            counts["http_responses"] += 1
            body = response.read()
            status = response.status
            content_type = response.headers.get("Content-Type", "")
        print(f"HTTP={status}|content_type={content_type}|bytes={len(body)}|seconds={time.monotonic()-started:.2f}")
        if status != 200 or "json" not in content_type.lower():
            raise RuntimeError("HTTP 狀態或 Content-Type 驗證失敗")
        payload = json.loads(body.decode("utf-8-sig"))
        counts["successful_parses"] += 1
        parsed = parse_response(payload)
        RAW.joinpath("cwa_buoy_observation.json").write_bytes(body)
        print(f"API_SUCCESS={payload.get('Success',payload.get('success'))}")
        print("LIUQIU_FOUND=True")
        print(f"OBSERVATIONS=latest selected; LATEST_OBSERVATION={parsed['observed_at']}")
        print(f"PARSED_FIELDS={json.dumps(parsed,ensure_ascii=False)}")
        print(f"COUNTS={counts}")
        return 0
    except urllib.error.HTTPError as exc:
        counts["http_responses"] += 1
        print(f"HTTP_ERROR={exc.code}|reason={exc.reason}")
    except Exception as exc:
        print(f"VALIDATION_OR_NETWORK_ERROR={type(exc).__name__}|message={exc}")
    print(f"COUNTS={counts}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
