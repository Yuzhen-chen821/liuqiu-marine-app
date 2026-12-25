"""從觀光署官方 ZIP 產出琉球鄉 CSV 與海岸景點 GeoJSON。"""
import csv
import json
from datetime import date
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
ZIP_PATH = ROOT / "data/raw/Attraction-json.zip"
OUT_CSV = ROOT / "data/processed/liuqiu_attractions.csv"
OUT_GEOJSON = ROOT / "data/processed/attractions.geojson"
SOURCE = "https://data.gov.tw/dataset/7777"
DOWNLOAD = "https://media.taiwan.net.tw/XMLReleaseAll_public/v2.0/Zh_tw/Attraction-json.zip"
TODAY = date.today().isoformat()

with ZipFile(ZIP_PATH) as archive:
    source_name = "AttractionList.json"
    raw = json.loads(archive.read(source_name).decode("utf-8-sig"))
rows = raw["Attractions"]
print(f"ZIP_OK={ZIP_PATH.exists()} member={source_name}")
print(f"ROOT_KEYS={list(raw)}")
print(f"TOTAL_ATTRACTIONS={len(rows)}")
print(f"FIRST_RECORD_KEYS={list(rows[0])}")
print("FIRST_RECORD=" + json.dumps(rows[0], ensure_ascii=False))
print("FIELD_PATHS: AttractionID,AttractionName,PositionLat,PositionLon,AlternateNames,UpdateTime; PostalAddress.City/Town/StreetAddress")

liuqiu = [r for r in rows if isinstance(r.get("PostalAddress"), dict)
          and r["PostalAddress"].get("City") == "屏東縣"
          and r["PostalAddress"].get("Town") == "琉球鄉"]
with OUT_CSV.open("w", encoding="utf-8-sig", newline="") as f:
    fields = ["AttractionID", "AttractionName", "AlternateNames", "City", "Town", "Address", "PositionLat", "PositionLon", "Description", "UpdateTime", "Source"]
    writer = csv.DictWriter(f, fieldnames=fields)
    writer.writeheader()
    for r in liuqiu:
        address = r.get("PostalAddress") or {}
        writer.writerow({"AttractionID": r.get("AttractionID"), "AttractionName": r.get("AttractionName"),
                         "AlternateNames": "、".join(r.get("AlternateNames") or []), "City": address.get("City"),
                         "Town": address.get("Town"), "Address": address.get("StreetAddress"),
                         "PositionLat": r.get("PositionLat"), "PositionLon": r.get("PositionLon"),
                         "Description": r.get("Description"), "UpdateTime": r.get("UpdateTime"), "Source": SOURCE})
print(f"LIUQIU_COUNT={len(liuqiu)}")
for r in liuqiu:
    a = r.get("PostalAddress") or {}
    print(f"LIUQIU_ROW|{r.get('AttractionName')}|{r.get('AttractionID')}|{a.get('StreetAddress')}|{r.get('PositionLon')},{r.get('PositionLat')}|aliases={r.get('AlternateNames')}")

targets = {
    "花瓶岩": ["花瓶岩"], "美人洞": ["美人洞"], "蛤板灣": ["蛤板灣", "蛤板灣沙灘", "威尼斯沙灘"],
    "中澳沙灘": ["中澳沙灘"], "杉福漁港": ["杉福漁港", "杉福港"], "大福漁港": ["大福漁港", "大寮(大福)漁港", "大寮漁港"],
    "烏鬼洞": ["烏鬼洞"], "厚石裙礁": ["厚石裙礁"]}
features = []
matched = set()
for target, names in targets.items():
    found = [r for r in liuqiu if r.get("AttractionName") in names or any(a in names for a in (r.get("AlternateNames") or []))]
    if not found:
        print(f"TARGET_MISSING|{target}|aliases_checked={names}")
        continue
    for r in found:
        matched.add(target)
        lat, lon = float(r["PositionLat"]), float(r["PositionLon"])
        features.append({"type": "Feature", "properties": {
            "id": r["AttractionID"], "name": r["AttractionName"], "target_name": target,
            "longitude": lon, "latitude": lat, "category": "海岸遊憩景點",
            "location_type": "交通部觀光署景點資料庫 PositionLon/PositionLat；資料庫提供的景點代表定位點，不保證為入口或地景幾何中心",
            "description": r.get("Description") or "觀光署景點資料未提供簡介。", "address": (r.get("PostalAddress") or {}).get("StreetAddress"),
            "alternate_names": r.get("AlternateNames") or [], "source": SOURCE, "download_url": DOWNLOAD,
            "retrieved_date": TODAY, "source_updated_at": r.get("UpdateTime")},
            "geometry": {"type": "Point", "coordinates": [lon, lat]}})
OUT_GEOJSON.write_text(json.dumps({"type": "FeatureCollection", "name": "liuqiu_coastal_attractions", "features": features}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(f"COASTAL_FEATURES={len(features)} TARGETS_MATCHED={sorted(matched)}")
