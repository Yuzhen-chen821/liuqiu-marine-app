"""依 RFC 7946 驗證專題 GeoJSON，並獨立檢查目標景點完整性。"""
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/processed"
FAIL = 0
TARGETS = {"花瓶岩", "美人洞", "蛤板灣", "中澳沙灘", "杉福漁港", "大福漁港", "烏鬼洞", "厚石裙礁"}
BOUNDS = {
    "attractions.geojson": (120.30, 120.43, 22.28, 22.40),
    "stations.geojson": (120.30, 120.43, 22.25, 22.37),
    "coral_monitoring.geojson": (120.30, 120.43, 22.28, 22.40),
}


def check(label, ok, detail):
    global FAIL
    print(f"{'PASS' if ok else 'FAIL'} | {label} | {detail}")
    FAIL += not ok


datasets = {}
for filename, bounds in BOUNDS.items():
    path = DATA / filename
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        check(f"{filename} JSON 解析", False, repr(exc))
        continue
    datasets[filename] = obj
    features = obj.get("features", [])
    check(f"{filename} FeatureCollection", obj.get("type") == "FeatureCollection" and isinstance(features, list), f"features={len(features)}；依 RFC 7946 不要求舊式 crs 欄位")
    ids = [f.get("properties", {}).get("id") for f in features]
    check(f"{filename} ID 唯一", None not in ids and len(ids) == len(set(ids)), f"筆數={len(ids)}，唯一={len(set(ids))}")
    coord_ok = True
    for f in features:
        p = f.get("properties", {})
        geom = f.get("geometry") or {}
        c = geom.get("coordinates", [])
        reason = []
        if geom.get("type") != "Point" or len(c) != 2:
            reason.append("geometry 非二維 Point")
        else:
            lon, lat = c
            if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in c):
                reason.append("座標非有限數值")
            else:
                if not (-180 <= lon <= 180 and -90 <= lat <= 90): reason.append("超出經度/緯度全球範圍，可能軸序錯誤")
                if not (bounds[0] <= lon <= bounds[1] and bounds[2] <= lat <= bounds[3]): reason.append(f"超出該類別合理範圍 {bounds} (lon_min,lon_max,lat_min,lat_max)")
                if p.get("longitude") != lon or p.get("latitude") != lat: reason.append("屬性 longitude/latitude 與 geometry 不一致")
        if reason:
            coord_ok = False
            print(f"COORD_FAILURE|id={p.get('id')}|name={p.get('name')}|geometry={c}|properties=({p.get('longitude')},{p.get('latitude')})|bounds={bounds}|reason={'；'.join(reason)}")
    check(f"{filename} 座標及軸序", coord_ok, f"Point [longitude, latitude]；類別範圍={bounds}；geometry/屬性一致")
    sources = all(all(f.get("properties", {}).get(k) for k in ("name", "source", "retrieved_date", "location_type")) for f in features)
    check(f"{filename} 來源欄位", sources, "名稱、來源、取得日期、座標用途皆非空")

attraction_features = (datasets.get("attractions.geojson") or {}).get("features", [])
found = {f.get("properties", {}).get("target_name", f.get("properties", {}).get("name")) for f in attraction_features}
missing = sorted(TARGETS - found)
check("八目標景點完整性（獨立檢查）", not missing, f"資料筆數={len(attraction_features)}；匹配={sorted(TARGETS & found)}；缺少={missing}")
coral = (datasets.get("coral_monitoring.geojson") or {}).get("features", [])
attraction_ids = {f.get("properties", {}).get("id") for f in attraction_features}
coral_ids = {f.get("properties", {}).get("id") for f in coral}
check("景點／珊瑚資料分離", not attraction_ids.intersection(coral_ids), f"跨資料集重複 ID={sorted(attraction_ids.intersection(coral_ids))}")
print(f"SUMMARY|failed_checks={FAIL}")
raise SystemExit(1 if FAIL else 0)
