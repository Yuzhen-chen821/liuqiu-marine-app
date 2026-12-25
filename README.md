# 小琉球海象與海岸遊憩安全監控平台

目前版本：**V2.2.3**。本專案使用 Solara、Leafmap（ipyleaflet 後端）與 Python，提供即時海象、海岸遊憩地圖、潮汐預報及長浪監測四個頁面。平台展示觀測資料與位置，不提供安全分級或下水建議。

## 本機啟動

使用專題 Python 3.12.10 `.venv`。依 `requirements.txt` 安裝課程既有依賴後，在 PowerShell 設定目前工作階段環境變數並啟動：

```powershell
$env:CWA_API_KEY = "你的中央氣象署 API Key"
$env:TDX_CLIENT_ID = "你的 TDX Client ID"
$env:TDX_CLIENT_SECRET = "你的 TDX Client Secret"
$env:TDX_WAVE_WATCH_URL = "https://tdx.transportdata.tw/api/cwa/api/v1/MED/product/raster/analysis/Wave_Watch"
& .\.venv\Scripts\python.exe -m solara run app.py --host 127.0.0.1 --port 8769
```

金鑰與 Client Secret 只透過環境變數讀取，不要寫入程式、README、驗證報告、`.env` 或 Git。未設定 TDX 變數時，長浪頁顯示尚未設定；CWA 海象及潮汐頁仍各自運作。

## 頁面與資料

- **即時監測**：中央氣象署 O-B0075-001 六項海象觀測、琉球鄉潮汐摘要及長浪摘要。
- **海岸遊憩地圖**：六個景點、CWA 小琉球浮標 46714D、珊瑚監測點與 TDX 長浪監測點；圖層可切換。
- **潮汐預報**：中央氣象署 F-A0021-001 琉球鄉預報事件。
- **長浪監測**：TDX Wave Watch ZIP/KMZ/KML 解析結果及來源文字狀態。

| 資料 | 來源 | 程式快取 |
|---|---|---|
| 海象 | 中央氣象署 O-B0075-001 | 900 秒 |
| 潮汐 | 中央氣象署 F-A0021-001，LocationId 10013220 | 86400 秒 |
| 長浪 | TDX CWA Wave Watch | 預設 3600 秒，為專案設計值；TDX 未公布此服務更新頻率 |

景點、站點及珊瑚資料是 `data/processed/` 內的靜態 GeoJSON。地圖底圖由內政部國土測繪中心提供。TDX KML 沒有結構化站碼欄位；小琉球浮標以名稱及位置對照 CWA 46714D，站碼來源仍是 CWA 站表。TDX/CWA 點位相近，地圖保留雙方原始座標並說明可能重疊。

TDX 描述中的原始狀態文字照原文呈現。查無資料、API 失敗或資料過期不代表沒有警示或安全。浮標觀測不等同岸際狀況，也不能單獨判斷下水安全。

資料來源與驗證紀錄見 `reports/`，包括 `data_sources.md`、`data_validation_v3.md`、`marine_api_validation.md`、`v22_api_validation.md`、`ui_validation_v222.md` 及 `wave_watch_validation.md`。

## 驗證

```powershell
& .\.venv\Scripts\python.exe -m py_compile app.py services\marine_api.py services\tide_api.py services\wave_watch_api.py tests\test_marine_service.py tests\test_tide_service.py tests\test_wave_watch_api.py tests\test_wave_watch_service.py
& .\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

V2.2.3 實際結果：Python 3.12.10 編譯通過，37 項單元測試通過。使用者另確認本機瀏覽器中四個功能頁面可顯示，且 CWA 即時海象、潮汐及 TDX 長浪皆成功取得資料。手動更新隔離、手機排版與真實多人使用仍待驗證；詳見 `reports/wave_watch_validation.md`。

## V3.0 空間分析

新增「空間分析」頁籤，以六個觀光署景點及 CWA 小琉球浮標 46714D 的既有 GeoJSON 計算 TWD97 TM2（EPSG:3826）直線距離，並顯示距離排序、統計摘要、景點至浮標連線及 1／2／3 公里累積 Buffer 圖層。輸出成果在 `data/processed/spatial_analysis/`。

環域使用 `covers`，Buffer 邊界上的點計入環域；累積環域與互斥距離組分開列示。1、2、3 公里是研究分析尺度，不是官方監測範圍或安全界線。距離是投影平面直線距離，不代表航線、步行距離或安全程度。

空間分析使用專題環境既有 GeoPandas、pyproj、Shapely；未新增依賴。方法、實際距離與驗證限制見 `reports/spatial_analysis_v3_validation.md`。V3.0 尚待本機瀏覽器驗收。
