# V3.0 空間分析驗證報告

## 分析範圍與來源

使用 `data/processed/attractions.geojson` 的六筆海岸遊憩景點，以及 `data/processed/stations.geojson` 中代碼 `46714D` 的小琉球浮標。來源資料只讀，沒有修改座標或屬性。

| 資料 | 筆數 | 來源 CRS 與依據 | 來源 |
|---|---:|---|---|
| 海岸遊憩景點 | 6 | WGS84（EPSG:4326）。輸入 GeoJSON 沒有舊式 `crs` member，遵循 RFC 7946；GeoPandas 實際讀取 CRS 為 EPSG:4326 | 交通部觀光署景點資料，資料來源欄為 `https://data.gov.tw/dataset/7777` |
| 小琉球浮標 | 1 | WGS84（EPSG:4326）；GeoPandas 實際讀取 CRS 為 EPSG:4326 | 中央氣象署測站 `46714D`，資料來源欄為 `https://oceanapi.cwa.gov.tw/restapi/v2/static/station/station_info.html` |

浮標原始 GeoJSON 座標是 `[120.37777, 22.31694]`，即經度、緯度。景點各自的屬性 `longitude`／`latitude` 均與 Point geometry 一致。分析前以 EPSG:4326 讀取並驗證座標範圍，轉為 TWD97 / TM2 zone 121（EPSG:3826）後才計算距離及建立 Buffer；分析圖層再轉回 EPSG:4326 輸出。

## 方法與邊界規則

1. 對景點與浮標 Point 執行 GeoPandas `.to_crs("EPSG:3826")`。
2. 以投影後 Point 的平面直線距離計算景點至浮標距離，單位為公尺；公里值為公尺除以 1000。
3. 以浮標點建立 1,000、2,000、3,000 公尺 Shapely Buffer，每象限 64 段近似圓形。
4. 使用 `buffer.covers(attraction_point)` 判定是否位於環域。`covers` 包含 Buffer 邊界上的點。
5. 1／2／3 公里是累積環域：2 km 包含 1 km 內點，3 km 包含 2 km 內點。互斥分組依中心距離切成 `0–1 km`、`>1–2 km`、`>2–3 km`、`>3 km`；恰好落在 1、2、3 km 時，歸入以該距離為上界的較近一組。

這些是研究設定的距離尺度，不是官方監測範圍或安全界線。距離代表投影平面直線距離，不是航線、步行路線或可通行距離；不表示下水、遊憩或海岸安全程度。

## 六個景點實際距離與環域結果

依 EPSG:3826 距離由近至遠排序。表內顯示公尺至小數二位、公里至小數三位；完整精度輸出保存在 CSV。

| 排序 | 景點（GeoJSON 原名） | 距離（m） | 距離（km） | ≤1 km | ≤2 km | ≤3 km | 互斥距離組 |
|---:|---|---:|---:|:---:|:---:|:---:|---|
| 1 | 厚石裙礁 | 1,824.31 | 1.824 | 否 | 是 | 是 | >1–2 km |
| 2 | 大寮(大福)漁港 | 1,976.30 | 1.976 | 否 | 是 | 是 | >1–2 km |
| 3 | 蛤板灣沙灘 | 2,661.37 | 2.661 | 否 | 否 | 是 | >2–3 km |
| 4 | 中澳沙灘 | 3,897.53 | 3.898 | 否 | 否 | 否 | >3 km |
| 5 | 美人洞 | 4,107.45 | 4.107 | 否 | 否 | 否 | >3 km |
| 6 | 花瓶岩 | 4,298.79 | 4.299 | 否 | 否 | 否 | >3 km |

統計摘要：6 個景點；最近 1,824.31 m；平均 3,127.62 m；最遠 4,298.79 m。累積環域內景點數為 1 km：0、2 km：2、3 km：3。互斥距離組筆數為 0–1 km：0、>1–2 km：2、>2–3 km：1、>3 km：3。

## 產出檔案

執行 `python -m services.spatial_analysis` 產生：

- `data/processed/spatial_analysis/attraction_buoy_distances.csv`：UTF-8 BOM，距離排序及累積環域欄位。
- `data/processed/spatial_analysis/attraction_buoy_distance_lines.geojson`：6 條 Point-to-Point 直線，輸出 CRS 為 RFC 7946 WGS84。
- `data/processed/spatial_analysis/buoy_buffers_1_2_3km.geojson`：3 個 Polygon Buffer，輸出 CRS 為 RFC 7946 WGS84。

兩份 GeoJSON 均沒有舊式 `crs` member；座標範圍及 geometry 類型已測試。原始景點及測站 GeoJSON 執行前後位元組相同。

## 介面整合

新增第五頁「空間分析」，包含 1／2／3 km 環域圖層切換、景點選單、所選景點至浮標連線、排序距離表、累積與互斥分組摘要，以及 CRS、方法、來源與限制說明。地圖景點點擊會同步選單與距離線。選取的浮標、景點、線與 Buffer 都使用相應輸出的真實座標；沒有偏移點位。

空間結果在 App 載入時由靜態 GeoJSON 計算，不呼叫 CWA 海象、潮汐或 TDX API。測試比較三個服務的計數器，分析前後沒有增加請求計數。

## 套件與實際驗證

使用專題 Python 3.12.10 `.venv`，既有套件版本：GeoPandas 1.2.1、pyproj 3.8.0、Shapely 2.2.0、Pandas 3.1.2；沒有新增或更改套件版本。

- `py_compile app.py services/spatial_analysis.py tests/test_spatial_analysis.py`：通過。
- `import app` smoke check：通過；6 筆景點、6 條距離線、3 個 Buffer。
- `python -m unittest discover -s tests -v`：42 項通過（marine 6、spatial 5、tide 7、Wave Watch parser 15、Wave Watch service 9）。
- 空間測試涵蓋來源 CRS、實際排序與距離、Buffer 數量、邊界包含、RFC 7946 座標、輸出檔、來源檔不變與 API 計數器不變。

本報告未把測試夾具當成觀測資料。尚未進行 V3.0 瀏覽器視覺驗收，桌面／手機版版面、環域圖層切換、地圖選點連線同步待使用者本機確認。V2.2.3 已保存於 commit `ff161e272f488c6ba52bba083d3ffd7cb1722370`、tag `v2.2.3`；V3.0 目前未 commit、未 push、未部署。
