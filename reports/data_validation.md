# 靜態空間資料驗證紀錄

查核日期：2026-12-24。驗證使用 Python 內建 `json`、`math`、`pathlib`，未新增套件。

## 實際執行結果

以 Python 讀取兩份 GeoJSON，逐一檢查 FeatureCollection 結構、欄位、ID、座標、CRS 標籤及幾何／屬性座標一致性。結果如下：

| 檢查 | 景點 | 浮標 | 結果 |
|---|---:|---:|---|
| Feature 數 | 3 | 1 | 通過（但景點資料未達需求 8 筆） |
| 重複 ID | 0 | 0 | 通過 |
| 缺失／非數值／越界座標 | 0 | 0 | 通過 |
| CRS 標籤 | CRS84（經緯度順序） | CRS84（經緯度順序） | 通過；等同 GeoJSON 常用 WGS84 經緯度表示 |
| geometry 與屬性經緯度相同 | 3/3 | 1/1 | 通過 |
| 必要來源欄位非空 | 3/3 | 1/1 | 通過 |
| 位置範圍合理性 | 3 點落於琉球嶼附近 | 位於小琉球南方外海 | 通過初步範圍檢查；仍須以底圖人工檢視 |

注意：CRS84 與 EPSG:4326 使用相同 WGS84 地理基準；此處明確寫出 CRS84 以符合 RFC 7946 GeoJSON 的經度、緯度軸序。若後續工具要求字面 EPSG:4326，讀取時可指定 CRS，但不可將座標順序反轉。

## 驗證程式

以下為本次檢查邏輯（僅使用 Python 內建模組）：

```python
import json
import math
from pathlib import Path

for filename in ["attractions.geojson", "stations.geojson"]:
    data = json.loads((Path("data/processed") / filename).read_text(encoding="utf-8"))
    features = data["features"]
    ids = [item["properties"]["id"] for item in features]
    assert len(ids) == len(set(ids))
    for item in features:
        lon, lat = item["geometry"]["coordinates"]
        assert math.isfinite(lon) and math.isfinite(lat)
        assert -180 <= lon <= 180 and -90 <= lat <= 90
        assert lon == item["properties"]["longitude"]
        assert lat == item["properties"]["latitude"]
        assert item["properties"]["source"]
    print(filename, "features=", len(features), "duplicate_ids=0", "valid_coordinates=", len(features))
```

## 尚未解決

1. 八個指定景點目前只確認並輸出 3 筆；另 5 個未以猜測座標補齊。
2. 花瓶岩、厚石裙礁所採座標是海洋保育署珊瑚監測測點，未證明是遊憩入口或地景中心。
3. 美人洞兩個政府來源點位約相差 0.28 公里，可能反映測站與遊憩入口定義不同。
4. 位置範圍檢查是數值範圍與官方地理描述的初步核對，尚未執行地圖截圖人工驗證。
5. 本階段不啟動網頁；互動、手機版、切換十次與程式啟動驗證留待網頁開發階段。
