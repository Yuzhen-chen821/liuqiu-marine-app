# 小琉球海象與海岸遊憩安全監控平台

目前開發版本：**V3.3（桌面瀏覽器初步驗收完成）**。使用者回報桌面版已完成初步驗收；手機版與逐項互動驗證仍待完成。本專案使用 Solara、Leafmap（ipyleaflet 後端）與 Python，提供即時海象、海岸遊憩地圖、潮汐預報、長浪監測及空間分析頁面。平台展示觀測資料與位置，不提供安全分級或下水建議。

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
- **空間分析**：保留 V3.0 景點至浮標距離排序與 1／2／3 公里累積環域；V3.3 另顯示 2019 行政區面外環代理朝向、CWA 共用快取波浪來向、自訂角度情境及探索性幾何阻隔結果。距離、方位差及幾何相交都不是安全判斷。
- **歷史海象分析（V4.1）**：唯讀查詢本機 DuckDB 中小琉球浮標 46714D 的 O-B0075-002／O-B0075-001 歷史觀測；可選日期範圍及逐時／每日尺度，呈現欄位完整度、時間完整率、四項時間序列、16 方位波向／風向玫瑰圖、每日統計與分頁原始紀錄。此頁只查本機資料庫，日期、尺度變更不呼叫 API；缺值不補 0、不插值。

V4.0 歷史資料庫位置為 `data/processed/marine_history/marine_history.duckdb`，歷史頁以獨立唯讀連線存取，程序內快取已選日期結果。原始歷史 ZIP 與 DuckDB 檔由 `.gitignore` 排除；資料檔不隨程式部署或提交。正式部署前須由維運者透過授權來源取得 CWA 歷史檔、執行 `scripts/import_marine_history.py` 初始化，再配置持久化儲存。若部署環境沒有資料庫，歷史頁顯示明確提示，其他頁面仍可使用。

| 資料 | 來源 | 程式快取 |
|---|---|---|
| 海象 | 中央氣象署 O-B0075-001 | 900 秒 |
| 潮汐 | 中央氣象署 F-A0021-001，LocationId 10013220 | 86400 秒 |
| 長浪 | TDX CWA Wave Watch | 預設 3600 秒，為專案設計值；TDX 未公布此服務更新頻率 |

景點、站點及珊瑚資料是 `data/processed/` 內的靜態 GeoJSON。地圖底圖由內政部國土測繪中心提供。TDX KML 沒有結構化站碼欄位；小琉球浮標以名稱及位置對照 CWA 46714D，站碼來源仍是 CWA 站表。TDX/CWA 點位相近，地圖保留雙方原始座標並說明可能重疊。

TDX 描述中的原始狀態文字照原文呈現。查無資料、API 失敗或資料過期不代表沒有警示或安全。浮標觀測不等同岸際狀況，也不能單獨判斷下水安全。

資料來源與驗證紀錄見 `reports/`。V3.1–V3.3 調查及驗收文件為 `v31_wave_grid_validation.md`、`v31_high_resolution_sources.md`、`v31_coastal_forecast_validation.md`、`v31_marine_spatial_sources.md`、`v32_coastal_orientation_validation.md`、`v33_wave_orientation_validation.md`。其他版本文件包含景點資料驗證、API 與 UI 驗證報告。

## 驗證

```powershell
& .\.venv\Scripts\python.exe -m compileall -q app.py services tests scripts
& .\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

V2.2.3 實際結果：Python 3.12.10 編譯通過，37 項單元測試通過。使用者另確認本機瀏覽器中四個功能頁面可顯示，且 CWA 即時海象、潮汐及 TDX 長浪皆成功取得資料。手動更新隔離、手機排版與真實多人使用仍待驗證；詳見 `reports/wave_watch_validation.md`。

## V3.0 空間分析

新增「空間分析」頁籤，以六個觀光署景點及 CWA 小琉球浮標 46714D 的既有 GeoJSON 計算 TWD97 TM2（EPSG:3826）直線距離，並顯示距離排序、統計摘要、景點至浮標連線及 1／2／3 公里累積 Buffer 圖層。輸出成果在 `data/processed/spatial_analysis/`。

環域使用 `covers`，Buffer 邊界上的點計入環域；累積環域與互斥距離組分開列示。1、2、3 公里是研究分析尺度，不是官方監測範圍或安全界線。距離是投影平面直線距離，不代表航線、步行距離或安全程度。

空間分析使用專題環境既有 GeoPandas、pyproj、Shapely；未新增依賴。方法、實際距離與驗證限制見 `reports/spatial_analysis_v3_validation.md`。V3.0 尚待本機瀏覽器驗收。

## V3.3 介面與海岸朝向

空間分析頁將波向模式、景點選擇、海岸取樣尺度及圖層控制集中在地圖上方；桌面版地圖與所選景點摘要並排，距離排序表和海岸朝向／波向比較表放在下方全寬區域。初始地圖以小琉球為中心並預留 3 公里環域視野。海岸向海法線使用綠色實線，波浪來向使用洋紅觀測虛線（模擬時為紫色虛線），景點至浮標距離使用橘色點線。

觀測模式只讀取既有 CWA 海象快取；自訂波向滑桿只重新計算幾何，不呼叫 API。詳細方法與限制可在頁面展開。使用者已回報桌面瀏覽器初步驗收完成；本次沒有逐項瀏覽器操作或截圖。手機排版、水平溢出、真實多人使用，以及完整互動項目仍待驗證，詳見 `reports/v33_wave_orientation_validation.md`。

V3.3 最終介面調整後，使用 Python 3.12.10 執行 `compileall` 通過、`app` 匯入成功，54 項單元測試全數通過；`git diff --check` 沒有 patch 格式錯誤。上述結果不涵蓋瀏覽器、完整地圖初始範圍、手機溢出或互動視覺驗收。

V4.1 歷史頁新增驗證見 `reports/v41_history_ui_validation.md`；新增測試涵蓋日期篩選、完整率與欄位缺值、方向圓形平均及 16 方位分組、空資料庫與空區間、快取、唯讀資源管理及 API 隔離。完整測試與語法檢查結果以該報告記錄。V4.1 尚待使用者在桌面及手機瀏覽器驗收。
