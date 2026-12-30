# 小琉球海象與海岸遊憩安全監控平台

目前工作版本：**V5.5.1 最終規格修正本機驗收中**，以 V5.5.0（commit `d770016`）為基礎。六個頁面包含即時監測、海岸遊憩地圖、潮汐預報、長浪監測、空間分析及歷史海象分析。本專案使用 Python 3.12、Solara、Leafmap（ipyleaflet 後端）與 DuckDB。平台展示官方觀測、預報及空間分析結果，不提供安全分級或下水建議。

## 本機啟動

使用專題 Python 3.12.10 `.venv`。依 `requirements.txt` 安裝課程既有依賴後，在 PowerShell 設定目前工作階段環境變數並啟動：

```powershell
$env:CWA_API_KEY = "你的中央氣象署 API Key"
$env:TDX_CLIENT_ID = "你的 TDX Client ID"
$env:TDX_CLIENT_SECRET = "你的 TDX Client Secret"
$env:TDX_WAVE_WATCH_URL = "https://tdx.transportdata.tw/api/cwa/api/v1/MED/product/raster/analysis/Wave_Watch"
$env:MARINE_DATA_MODE = "snapshot"
& .\.venv\Scripts\python.exe -m solara run app.py --host 127.0.0.1 --port 8769
```

金鑰與 Client Secret 只透過環境變數讀取，不要寫入程式、README、驗證報告、`.env` 或 Git。未設定 TDX 變數時，長浪頁顯示尚未設定；CWA 海象及潮汐頁仍各自運作。

`MARINE_DATA_MODE` 可設為 `snapshot` 或 `live`。未設定或值無效時保守使用 `snapshot`。Render 若要預設即時資料，請在 Dashboard 的 Environment Variables 設定 `MARINE_DATA_MODE=live`；這不會將 API 憑證放入 image 或 Git。Snapshot 缺檔時顯示缺資料，不會自動回退到 Live。

## 頁面與資料

- **即時監測**：中央氣象署 O-B0075-001 六項海象觀測、琉球鄉潮汐摘要及長浪摘要。
- **海岸遊憩地圖**：六個景點、CWA 小琉球浮標 46714D、珊瑚監測點與 TDX 長浪監測點；圖層可切換。
- **潮汐預報**：中央氣象署 F-A0021-001 琉球鄉預報事件。
- **長浪監測**：TDX Wave Watch ZIP/KMZ/KML 解析結果及來源文字狀態。
- **空間分析**：保留 V3.0 景點至浮標距離排序與 1／2／3 公里累積環域；V3.3 另顯示 2019 行政區面外環代理朝向、CWA 共用快取波浪來向、自訂角度情境及探索性幾何阻隔結果。距離、方位差及幾何相交都不是安全判斷。
- **歷史海象分析（V4.1）**：唯讀查詢本機 DuckDB 中小琉球浮標 46714D 的 O-B0075-002／O-B0075-001 歷史觀測；可選日期範圍及逐時／每日尺度，呈現欄位完整度、時間完整率、四項時間序列、16 方位波向／風向玫瑰圖、每日統計與分頁原始紀錄。此頁只查本機資料庫，日期、尺度變更不呼叫 API；缺值不補 0、不插值。

V4.0 當時的歷史資料庫位置為 `data/processed/marine_history/marine_history.duckdb`，歷史頁以唯讀連線存取。該版本的資料庫未納入部署。自 V5.4 起，已核准的精簡歷史 CSV 可由 Docker builder 離線建立 DuckDB；V5.5.0 也將三種核准快照納入相同 builder 流程。部署結果位於 `data/processed/`，不提交 DuckDB／WAL；若 builder 沒有取得有效核准輸入，歷史頁會提示缺少資料庫，其他頁面仍可使用。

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

V4.2 在「歷史海象分析」同頁使用既有日期範圍，新增 46714D 歷史波浪來向與六景點代理向海法線的最小夾角統計、四級 100% 堆疊圖、夾角時序與 50／100／200 m 敏感度比較。只查本機 DuckDB，不呼叫 API。方法與完整 30 天實際結果見 `reports/v42_spatiotemporal_validation.md`；此結果是 2019 行政區面外環代理與單一浮標的探索性比較，不是海岸實測或安全判定。V4.2 尚待本機瀏覽器驗收。

V4.3 的「海岸遊憩地圖」及「空間分析」支援點位地圖點選、景點下拉同步、清除選取及中性色高亮；監測詳情沿用既有資料快照，未增加 API 請求。空間分析距離線須同時有選取景點且開啟圖層才會繪製。圖層切換重用 session 內 Map widget，只更新 overlay layers；裝飾幾何不攔截點位互動。驗證紀錄見 `reports/v43_map_interaction_validation.md`。桌面瀏覽器已實測主要互動；手機實機、觸控及真實多人測試仍待驗證。

V4.3.1 已修正 ipyleaflet 0.20.0 的 GeoJSON 點擊 callback 註冊方式，桌面瀏覽器實測地圖點選、下拉同步、資訊面板更新、清除選取及圖層切換；完整測試為 82 項通過。手機實機、真實多人並行與有 TDX 資料時的重疊按鈕尚未驗證。互動診斷訊息只以 DEBUG 層級保留，預設不輸出。

V4.3.2 調整六頁響應式版面：手機導覽為兩欄三列、即時海象卡片為兩欄、地圖與內容採單欄，歷史與潮汐圖表及資料表改用窄版排版。使用者已回報在 390×932 px 手機模擬畫面看到兩欄三列導覽、即時海象卡片、會隨容器調整的地圖，且景點可以選取。完整 viewport 寬度量測、六頁逐頁檢查、實機手機、內容容器裁切檢查及截圖仍待補；詳細區分見 `reports/v432_responsive_validation.md`。

## V5.0 部署前檢查

- Docker 容器使用 Python 3.12 slim；Solara 綁定 `0.0.0.0`，讀取 Render 的 `PORT` 環境變數（未設定時使用 7860）。Render 環境變數只在 Dashboard 設定，不放入程式碼、README 或 Git。
- `.dockerignore` 排除 `.venv`、`.env*`、`data/raw/`、本機 DuckDB、測試、腳本與報告，避免把工作站資料和憑證檔帶入建置內容。容器仍包含 `data/processed/` 的六頁所需靜態 GeoJSON 與海岸朝向代理成果。
- 本機 DuckDB 有 721 筆小琉球浮標觀測，但 `.gitignore` 與 `.dockerignore` 均排除該資料庫及 CWA 原始 ZIP。政府資料開放平臺將 dataset 122138 標為「政府資料開放授權條款第 1 版」，CWA 的 O-B0075-001／002 產品頁則標為「氣象資料開放平臺使用規範」；在兩者授權適用關係獲 CWA 確認前，歷史快照不納入部署或 Git。沒有資料庫時，歷史頁顯示缺少資料庫提示，其餘頁面仍可使用。
- 歷史快照若取得明確部署授權，優先採可檢查的 46714D CSV 加離線初始化程式，並在 Docker image build 階段建成唯讀 DuckDB。這讓免費 Render 服務重建時能由固定快照重現，不需付費持久磁碟；資料更新需重新審核授權、更新快照並重建 image。Render 一般檔案系統是暫存，執行期間的寫入不作為長期保存方式。
- Docker CLI 未安裝於目前工作環境，故本機 Docker build 與容器啟動尚未實測；請以報告列出的 Render build/start 驗收項目確認。

## V5.1 歷史快照初始化準備

新增 `services/marine_history_snapshot.py` 與 `scripts/build_marine_history_snapshot.py`，支援從既有 DuckDB 唯讀匯出完整欄位 CSV、檢查 SHA-256／record hash／測站與時間／筆數／有效波向，並在 Docker builder stage 從 CSV 初始化 `data/processed/marine_history/marine_history.duckdb`。預設核對目標為 721 筆、717 筆有效波向，以及 2026-11-27 23:00 至 2026-12-27 23:00（UTC+08）。Builder 需要快照 manifest 明確註記 `license_confirmed: true`；CSV 匯出命令也需要 `--confirm-license`。

尚未確認 CWA 歷史資料快照可公開再散布，因此沒有匯出真實 CSV、沒有建立真實部署資料庫，也沒有 push 或重新部署。`.gitignore` 排除 `data/deploy_private/`；`.dockerignore` 只允許將來經核准的 CSV 與 manifest 作為 Docker build input。Runtime image 從 builder 只複製 App、服務模組及 `data/processed/`，不複製私有輸入 CSV。沒有快照時 Docker build 明確略過 DB；歷史頁維持缺資料提示，其餘五頁照常載入。

本次初始化流程只用單元測試中的合成三筆資料驗證，結果與合成來源 DB 的所有觀測欄位及歷史分析相同。真實 721 筆資料只作唯讀完整性盤點，尚未用 CSV 重建；Docker build 尚未執行。詳見 `reports/v51_history_snapshot_validation.md`。

## V5.2 全站 Live／Snapshot 展示模式

網站預設使用 **快照模式（Snapshot）**。Render image 由 Docker builder 從 `data/deploy_private/` 中 manifest 核准的輸入建立 `data/processed/deployment_snapshots/`；本機若沒有部署輸出，才會讀取 `data/raw/marine/` 的既有原始快照。Snapshot 不呼叫 CWA 海象／潮汐 API、TDX 資料 API 或 TDX Token API。底圖仍需網路圖磚，因此「離線」指資料 API 離線，不代表整站可在完全斷網時顯示地圖。介面標示觀測／預報／監測時間、來源擷取時間（有 manifest 時）及非即時狀態。缺少快照時顯示缺資料，不回退到 Live。

使用者可手動切到 **即時模式（Live）**。只有進入需要即時資料的頁面時才呼叫該頁資料來源，並使用現有程序共用快取：CWA 海象 TTL 900 秒、CWA 潮汐 TTL 86400 秒、TDX Wave Watch TTL 3600 秒（專案設計值）。景點選擇不觸發資料請求；歷史頁不呼叫即時 API。各頁更新按鈕只更新該資料來源。TDX access token 仍由既有服務依 `expires_in` 共用快取。即時連線仍需在本機 PowerShell 或 Render Dashboard 設定環境變數。

## V5.3 雲端資料整合準備

部署輸入位於 `data/deploy_private/`，以 `deployment_manifest.json` 逐資料集核准及驗證來源、授權狀態、取得時間、SHA-256 與顯名資訊。V5.4.0 當時只放行歷史 CSV 與 manifest；V5.5.0 已另外放行核准的海象 JSON、琉球潮汐 JSON、TDX Wave Watch ZIP，並保留原始大型來源檔、DuckDB／WAL、憑證及 `.venv` 排除。Docker build 透過 `scripts/build_deployment_snapshots.py --optional` 離線驗證實際列出的資料集並建立快照與歷史 DuckDB，不呼叫 API；輸出由 runtime image 複製，資料庫本身不提交 Git。

V5.3.0 的歷史盤點曾將 CWA 即時海象 O-B0075-001、潮汐 F-A0021-001 與 TDX Wave_Watch 列為待查。V5.5.0 已另依各產品資料集／TDX 授權說明核對並記錄於部署 manifest；V5.3.0 的待查文字是當時狀態，不代表目前狀態。缺少 DuckDB 時，歷史頁會顯示明確提示，不暴露伺服器路徑。

## V5.4 歷史海象資料部署

政府資料開放平臺資料集 122138 將 30 天與 48 小時海象資源分別連到 CWA O-B0075-002／001，並明列政府資料開放授權條款第 1 版。V5.4 本機歷史快照的 721 筆資料皆可回溯至 O-B0075-002 原始 ZIP，且 DB 所記來源 SHA-256 與本機原檔相符；依該資料集授權納入精簡歷史 CSV。網頁標示中央氣象署、產品編號、資料期間、資料集與授權版本。完整依據及雜湊見 `reports/v54_history_deployment_validation.md`。

Docker 使用既有 `scripts/build_deployment_snapshots.py` 與 V5.1 CSV→DuckDB initializer。manifest 只列已確認的 `history` 項目；CWA 即時、潮汐及 TDX 長浪快照不在輸入中，因此不會阻擋歷史 DB 建置。CSV 只進 builder stage，runtime image 複製初始化後 DuckDB 與授權來源 manifest，不帶原始 ZIP、工作站絕對路徑、API 憑證或 WAL。106 項單元測試與本機離線 builder 驗證通過；Docker／Render 尚未實測。細節見 `reports/v54_history_deployment_validation.md` 與 `reports/v54_release_notes.md`。

### 額度估算與限制

在持續有人選用 Live、且每一服務每次 TTL 到期後都再次被使用的條件下，單一 Python 程序的理論呼叫上限約為：CWA 海象 `86400/900 = 96` 次／日（約 2,880 次／30 日）、CWA 潮汐最多 1 次／日（約 30 次／30 日）、TDX Wave Watch `86400/3600 = 24` 次／日（約 720 次／30 日），另加 TDX Token 約 1 次／日（約 30 次／30 日，依 86,400 秒效期與更新緩衝）。總計約 122 次 HTTP 請求／日、3,660 次／30 日。這是「快取到期後仍持續有人觸發」估算；無人切入 Live 時為 0 次。多個服務程序／Render instance 各有自己的程序快取，無法共用上述單程序上限；手動強制更新也可能增加請求。

CWA 官方文件未列出本專題 API Key 的固定每日額度，需以會員後台及實際方案為準。README 的 122 次／日、3,660 次／30 日是單一程序、Live 持續有人觸發時的 HTTP 請求量估算，不是 TDX 點數估算。TDX 通用文件建議 OData `$select` 等參數，但未找到 Wave Watch ZIP 端點接受 `$select` 的產品文件或實測證據，程式不加入也不宣稱支援。V5.5.1 正式 HTTP 路徑會送出 `Accept-Encoding: gzip`，按 `Content-Encoding` 解碼 gzip，並保留未壓縮 ZIP；目前沒有新的真實端點回應標頭，因此只能確認程式支援，不能宣稱 Wave Watch 端點實際回傳 gzip。詳見 `reports/v551_spec_validation.md`。

## 版本紀錄

- **V5.2.0（本機版）**：以 `MARINE_DATA_MODE` 控制啟動預設值；Snapshot 預設離線展示，Render 可明確設定 Live。Live 僅在進入需要的資料頁時使用既有 TTL；保留六頁與歷史查詢。發行檢查及未驗證項目見 `reports/v52_release_notes.md`、`reports/final_spec_compliance.md`。

## V5.5.0 Snapshot 部署整合（穩定基線）

V5.5.0 沿用 V5.4.1 的 `services/deployment_snapshots.py`、`services/data_mode.py` 及 Docker builder。固定部署輸入放在 `data/deploy_private/`，透過 `deployment_manifest.json` 逐資料集核對授權狀態、官方來源、取得時間、來源原檔 SHA-256、部署檔 SHA-256 與來源標示。Docker build 階段離線產生部署快照及 DuckDB；不呼叫 API。App 的六個頁面仍使用同一個 `MARINE_DATA_MODE`，缺快照不會回退到 Live。

| 部署資料 | 官方來源／授權查核 | 固定資料時間與內容 | 檔案大小 |
|---|---|---|---:|
| CWA 海象 O-B0075-001 | [政府資料開放平臺 122138](https://data.gov.tw/dataset/122138) 將 48 小時資源連至 O-B0075-001，並列政府資料開放授權條款第 1 版；顯名標示中央氣象署、產品碼及資料集。CWA 平台取用規範另列於 manifest。 | 來源擷取時間 2026-12-24 23:57:01 +08；只保留測站 46714D，49 個原始觀測紀錄；最新觀測 2026-12-24 23:00 +08。 | 29,506 B |
| CWA 潮汐 F-A0021-001 | [政府資料開放平臺 7038](https://data.gov.tw/dataset/7038) 明列相關產品 F-A0021-001、政府資料開放授權條款第 1 版及每日更新；CWA 平台取用規範另列於 manifest。 | 來源擷取時間 2026-12-25 14:27:35 +08；琉球鄉 LocationId 10013220；114 個滿／乾潮事件，預報範圍 2026-12-25 至 2027-01-25。 | 18,988 B |
| TDX Wave_Watch | [TDX CWA 服務目錄](https://tdx.transportdata.tw/data-service/cwa) 與 [TDX 平台說明](https://tdx.transportdata.tw/about/tdx)；TDX 說明標準化轉化服務依政府資料開放授權條款第 1 版供應。這項判斷依平台授權說明，不是只依「免審核」。 | 來源擷取時間 2026-12-25 09:07:34 UTC；保留原始 ZIP→KMZ→KML 格式及小琉球浮標圖徵；原 KML 更新文字「12 月 25 日 16:00」未補年份／時區。 | 21,334 B |
| 歷史 CSV／manifest／DuckDB | V5.4.0 既有 721 筆 CSV 及來源 manifest，沿用其已記錄的 O-B0075-002 授權與來源依據。 | 721 筆唯一觀測、717 筆有效波向，2026-11-27 23:00 至 2026-12-27 23:00 +08。DuckDB 由 Docker build 產生，不提交 DB/WAL。 | CSV 1,106,224 B |

快照日期較舊，Snapshot 模式明確標示非即時；建置時間不會代替觀測、預報或原始 KML 更新時間。Live 模式仍按需載入並沿用海象 900 秒、潮汐 86,400 秒及 TDX 3,600 秒程序共用 TTL；在使用者持續觸發、單一程序的理論上限約 122 次請求／日（CWA 海象 96、潮汐最多 1、TDX 資料 24、Token 約 1），30 日約 3,660 次。無人使用 Live 時不呼叫；多 Render instance 各自有程序快取。TDX 3600 秒是專案設計值，不是官方更新承諾。Snapshot 跨六頁不呼叫以上四類 API，底圖圖磚請求不計入資料 API 次數。

每份部署輸入都在 `.gitattributes` 設為 `-text`，禁止 Git 換行轉換。V5.5.0 本機使用暫存 Git index 和 `git checkout-index` 比對工作樹、Git blob 與模擬 checkout 的 SHA-256，六個歷史／快照輸入檔逐位元組一致。V5.5.0 的 Docker image build、Render 部署及瀏覽器畫面未實測，詳見 `reports/v55_snapshot_deployment_validation.md`。

## V5.5.1 最終規格修正（本機驗收）

Wave Watch 正式 HTTP client 已支援單層 HTTP gzip 解碼、解壓大小上限、重複解壓防護，並維持直接回傳 ZIP 的相容性。Snapshot 來源擷取時間優先讀部署 manifest 的 `retrieved_at`；manifest 缺少時間時，介面會標示「未提供」，並把本機檔案修改時間另列且明確說明不是來源擷取時間。觀測／預報有效時間、來源擷取時間與檔案修改時間分開呈現。

截至本次本機驗收，Wave Watch 真實端點的 `Content-Encoding` 未重新取得，故端點是否實際回傳 gzip 仍待驗；`$select` 也沒有 Wave Watch 產品級文件或真實測試證據。使用者已回報六大功能頁面及 Live／Snapshot 模式切換於本機瀏覽器驗收正常；本工作階段未自行取得畫面證據。Docker 與 Render Runtime／Build Logs 未重測；測試數量與證據見 `reports/v551_spec_validation.md`。
