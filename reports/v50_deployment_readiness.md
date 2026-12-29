# V5.0 部署前整備檢查

檢查日期：2026-12-29（本機工作階段）

專案：`liuqiu-marine-app`
部署狀態：未 push、未部署，未建立付費服務。

## 摘要

V4.2 至 V4.3.1 的程式整合範圍已檢查。專題 Python 3.12.10 環境執行 83 項單元測試全數通過、語法編譯、`app` 匯入與 `pip check` 均通過。本機只讀 DuckDB 確認有 721 筆 46714D 觀測、717 筆非空波向，時間為 2026-11-27 23:00 至 2026-12-27 23:00（Asia/Taipei，UTC+08）。

**歷史快照尚不可放進部署資料或 Git。**政府資料開放平臺 dataset 122138 將授權標示為「政府資料開放授權條款－第 1 版」；CWA 的 O-B0075-001 與 O-B0075-002 產品頁卻將授權標示為「氣象資料開放平臺使用規範」。在 CWA 確認兩者適用關係前，沒有匯出 CSV、沒有建立離線初始化器，也沒有更改 Git/Docker 忽略規則來放行歷史資料。

## 1. 資料來源與授權查核

| 官方頁面 | 本次核對內容 | 對部署的判斷 |
|---|---|---|
| [政府資料開放平臺 dataset 122138](https://data.gov.tw/dataset/122138) | 頁面列出 O-B0075-001（48 小時）及 O-B0075-002（30 天）兩項 CWA API，提供機關為中央氣象署，標示免費；資料集授權欄為「政府資料開放授權條款－第 1 版」，並註明 O-B0075-002 每日更新。 | 該頁所引用的第 1 版條款允許重製、散布、公開傳輸、編輯及改作，並要求明確標示原資料提供機關。 |
| [CWA O-B0075-001](https://opendata.cwa.gov.tw/dataset/all/O-B0075-001) | CWA 產品頁列出測站代碼、觀測時間、浪高、浪向、週期、海溫、風與海流等欄位，更新頻率標示 4/hr，授權欄為「氣象資料開放平臺使用規範」。 | CWA 使用規範頁未能在本次查核中取得可判讀的完整條文；此產品頁的授權標示與 data.gov.tw 不同。 |
| [CWA O-B0075-002](https://opendata.cwa.gov.tw/dataset/all/O-B0075-002) | CWA 產品頁列為 30 天海象資料，頁面標示每日更新、免費，授權欄為「氣象資料開放平臺使用規範」。 | 需由 CWA 確認是否允許把篩選後的逐時 46714D 歷史資料固定公開於 Render 網站及其 image/repository 建置流程。 |
| [政府資料開放授權條款第 1 版](https://data.gov.tw/license) | 第二條授予重製、散布、公開傳輸、編輯與改作等權利；第三條要求顯名標示資料提供機關聲明。 | 若 CWA 確認 O-B0075-002 在此專案情境適用該授權，網站和快照說明須標示 CWA、產品名稱及來源網址，且不得暗示 CWA 背書。 |

授權待確認事項：

1. data.gov.tw dataset 122138 所列第 1 版條款，是否涵蓋透過 CWA 會員授權碼取得的 O-B0075-002 原始產品及其精簡歷史觀測衍生物。
2. 是否允許將篩選後的 721 筆、帶來源與取得日期的 CSV 置於公開 Git repository，並打包於免費 Render container image 供網站公開查詢。
3. 顯名聲明需採用的正式文案、是否有額外引用格式或快照再散布限制。

在取得 CWA 書面或明確官方文件確認前，不散布原始 ZIP、CSV 或 DuckDB，也不把它們放入 image。原始 ZIP 41,944,095 bytes（約 40 MiB）不會提交或納入 Docker context。

## 2. 本機歷史資料核對

本次以 `.venv` Python 3.12.10 透過 DuckDB `read_only=True` 查詢本機資料庫；未呼叫 API、未修改資料庫。

```text
ROWS=721
VALID_WAVE_DIRECTION=717
RANGE=(2026-11-27 23:00:00+08:00, 2026-12-27 23:00:00+08:00)
STATIONS=[('46714D',)]
```

來源資料庫檔案為 2,371,584 bytes，表 `marine_observations` 保留觀測原始時間字串、六項數值欄位、來源產品、來源檔名、來源檔 SHA-256、來源發布時間、批次識別、逐筆 hash、原始 payload JSON 與匯入時間。波向缺值保留為 SQL `NULL`；沒有以 0 代替。資料庫中的其餘稽核表記錄匯入批次與來源修訂。

V4.2 的程式與報告目前在工作樹，V4.2 測試會對本機來源 DB 執行全期間資料檢查；但因沒有可公開的部署 CSV，尚不能聲稱乾淨環境重建後的 V4.2 結果與來源 DB 相同。該項部署快照比對列為未完成，不能用本機來源 DB 的結果代替。

## 3. 授權確認後的免費部署方案

此方案是待授權確認後的建議，**本次尚未建立或執行**：

1. 由原有來源 DB 的 `marine_observations` 表只匯出 46714D 的 721 列；完整保留原始欄值、缺值、原始時間、來源欄位與 payload，不補值、不轉換觀測值。原始 41.9 MB ZIP 不納入 Git。
2. 以有明確空值 sentinel 的 UTF-8 CSV 作為可審閱快照，寫入來源、授權、快照日期、列數、欄位規格及 SHA-256 說明。
3. 建立純離線初始化程式，從 CSV 重建 DuckDB schema 與資料表；初始化禁止呼叫 API。以隔離臨時資料庫檢查 721 列、時間範圍、717 個非空波向及 V4.2 查詢結果，再產生 deployment DB。
4. 在 Docker build 階段從已核准 CSV 建立資料庫 image layer，應用程式以唯讀連線開啟它。免費 Render 服務不依賴 runtime 磁碟寫入；快照更新需重新建置 image。資料庫與 CSV 都只在授權核可後加入必要的 Git/Docker allowlist。
5. 使用單一免費 web service 的固定研究快照，不建立付費磁碟。若需持續累積或線上更新歷史資料，免費服務的暫存檔案系統不適合；屆時需另評估授權資料倉儲或伺服器型資料庫。

## 4. Render、Python 與啟動設定

| 項目 | 目前設定與檢查 | 狀態 |
|---|---|---|
| Container Python | `python:3.12-slim` | major/minor 為 3.12；tag 未固定 patch，尚無 Docker image 實測。 |
| 專題 Python | 3.12.10 `.venv` | 已用於 83 項單元測試、編譯與匯入。 |
| 直接套件 pin | Solara 1.62.1、Leafmap 0.63.1、ipyleaflet 0.20.0、DuckDB 2.0.1 | `pip check` 通過。GeoPandas、pyproj、Shapely、requests 由目前 dependency resolution 帶入，未在 requirements.txt 明確 pin；乾淨 Linux build 仍需驗證。 |
| 啟動 | `solara run app.py --host=0.0.0.0 --port=${PORT:-7860} --production` | Dockerfile 已使用 Render 提供的 `PORT`，未設定時 fallback 7860。 |
| Docker build | `docker` 命令在本機不存在 | 未執行 build 或 container smoke test。 |
| 免費服務資料保存 | 固定資料隨 image build，而非 runtime 寫入 | 需要授權核可後才能加入歷史快照；沒有資料庫時歷史頁提供明確缺資料狀態。 |

目前 `Dockerfile` 已具備 Python 3.12、requirements 安裝、`0.0.0.0` bind 及 `$PORT` 啟動方式，不需因未核准快照而修改。`.dockerignore` 排除 `.git/`、`.venv/`、`.env*`、全部 `data/raw/`、`data/processed/marine_history/`、tests、scripts、reports、notebooks 及 outputs。`.gitignore` 排除 `.venv`、`.env*`、原始海象資料、CWA ZIP、DuckDB 與 WAL。沒有改成追蹤任何歷史資料。

## 5. 程式、靜態資料與六頁載入

V4.2–V4.3.1 的版本整合程式範圍如下：

- `app.py`、`services/marine_history_ui.py`
- `services/historical_coastal_analysis.py`、`services/map_interaction.py`
- `tests/test_historical_coastal_analysis.py`、`tests/test_map_interaction.py`
- `reports/v42_spatiotemporal_validation.md`、`reports/v43_map_interaction_validation.md`
- `README.md` 與排除原始/敏感檔的 `.dockerignore`

六個頁面的點位 GeoJSON、V3.0 空間分析成果及 V3.2 海岸朝向代理成果已由既有 `data/processed/` 追蹤；V4.2 衍生分析由程式根據 DuckDB 和 `coastal_orientation.csv` 計算，不需 API。歷史頁在無 DB 時有程式層缺檔提示和單元測試。`import app` 僅證明模組可匯入，不等於六個頁面都已在瀏覽器完成載入。

上一輪 localhost 8791 顯示的空間分析 DOM 是瀏覽器保留的舊畫面；本次查到 8791 沒有可用的 HTTP listener，點擊「歷史海象分析」後內容未變，故不是有效的即時頁籤測試，也不能用當時 1280 px 的寬度讀值當成桌面版通過證據。

## 6. 機密、API 快取與安全保底

- 只檢查四個變數是否設定，不輸出值：`CWA_API_KEY`、`TDX_CLIENT_ID`、`TDX_CLIENT_SECRET`、`TDX_WAVE_WATCH_URL` 本次環境均未設定；未發起即時 CWA/TDX 請求。正式部署時應於 Render Dashboard 設定，不能寫在 Git、README 或 image build args。
- 本次檔案盤點沒有發現 `.env`、`.env.*`、`.pem`、`.key` 或檔名含 secret 的專案檔。敏感值掃描只回報命中狀態，不列出內容。
- CWA 海象、潮汐、TDX 長浪仍維持各自程序內 TTL/鎖與過期回退。切換歷史分析只查 DB；單元測試驗證歷史查詢不呼叫 API。程序層快取不跨多 worker/多實例，本次沒有真實多人併發測試。
- DuckDB 歷史讀取使用唯讀連線；缺 DB 時歷史頁回報缺資料，不阻擋 `app` 匯入。未加入 WAL 或資料庫檔到 Git/Docker。
- V4.3 暫時互動診斷 logger 已設為預設停用；測試確認正式預設不輸出點位除錯資訊。測試 runner 的錯誤 fixture 會輸出預期的 KML parse diagnostic，不含憑證。

## 7. 實際驗證結果

使用 `.venv\Scripts\python.exe`：

| 檢查 | 實際結果 |
|---|---|
| Python 版本 | `Python 3.12.10` |
| 單元測試 | `Ran 83 tests in 5.095s — OK` |
| compile | `python -m compileall -q app.py services tests scripts`，通過 |
| import | `import app`，輸出 `APP_IMPORT=OK` |
| 套件相依 | `python -m pip check`，輸出 `No broken requirements found.` |
| 空間／歷史 DB | read-only SQL：721 rows、717 non-null wave direction、46714D、指定時間範圍 |
| diff 格式 | `git diff --check`，通過（Git 僅提示 README/app.py 的 LF 可能轉 CRLF） |
| Docker | 未測；本機找不到 Docker CLI |
| API | 未測；環境變數未設定 |
| 瀏覽器 | 空間分析頁可見；1280 px 文件寬度等於 viewport；頁籤點擊未切換，不能宣稱六頁瀏覽器測試通過 |

### 本次 V5.0 最終驗收補充（2026-12-29）

| 項目 | 實際結果 |
|---|---|
| 8791 既有頁籤故障診斷 | 瀏覽器舊頁仍保留 UI DOM，但後端已無法回應；頁籤點擊沒有伺服器端互動回應。曾嘗試啟動同埠時收到 WinError 10048，後續查詢未能確認原占用程序，因此沒有終止任何未知程序。 |
| 最新程式本機啟動 | 在空出的 8792 執行 `.venv` 的 Solara production 啟動命令；Solara 載入前端 bundle 時對 `cdn.jsdelivr.net` DNS 解析失敗，本機 HTTP 請求逾時，未進入可互動頁面。已停止本次無法完成啟動的程序。 |
| 六頁 desktop/mobile 操作 | 未測。因無可操作的 live browser session，六頁導覽、地圖點選、圖層切換、日期篩選與手機寬度都不能標為通過。 |
| 兩個獨立瀏覽器 session | 未測。單元測試仍驗證 session-local selection state；但沒有兩個實際瀏覽器 session 的互動證據。 |
| API 快取共享與重疊點 | 模組單元測試覆蓋各服務 cache/single-flight；本次四個憑證變數均未設定，沒有 live CWA／TDX 呼叫，無法驗證兩個 session 的實際共用快取或 CWA／TDX 重疊點點選。 |
| 缺少歷史 DB | 現有單元測試 `test_empty_date_range_and_missing_database_are_explicit` 通過，驗證缺檔狀態呈現；`import app` 通過。沒有在可互動瀏覽器中驗證其餘頁面。 |
| Git remote | `git remote -v` 無輸出，目前沒有設定 remote。 |
| 追蹤資料檢查 | 沒有追蹤 `.env`／憑證、CWA 歷史 ZIP、DuckDB 或 WAL。**既有追蹤檔 `data/raw/Attraction-json.zip` 是先前旅遊景點原始 ZIP，本次未新增或移除它；因此若要求整個歷史 repository 完全不含任何原始 ZIP，此條仍不符合。** `.dockerignore` 排除整個 `data/raw/`，該檔不進 Docker context。 |
| 工作樹 | V4.3 stdout/stderr、V4.3 unittest 輸出與 V5.0 unittest 輸出仍未追蹤，沒有加入 commit。 |

本次 83 項 unittest 重新執行結果：`Ran 83 tests in 2.694s — OK`。`compileall`、`pip check`（No broken requirements found）及 `import app` 也重新通過。測試中的 malformed KML fixture 會產生一個唯一檔名的 ignored ZIP，沒有覆寫任何既有 raw file。

完整 unittest 終端輸出另存本機 `reports/v50_unit_test_output.txt`，該輸出檔不納入版本提交。

## 8. Git 整合與版本標籤

目前檢查起點為 `55b4454 feat: add v4.1 marine history analysis`，工作樹在本次前沒有 staged 檔案；既有標籤清單沒有 v4.2 或 v4.3.1。整合 commit 僅應包含 V4.2–V4.3.1 程式、測試、版本報告、README 和 `.dockerignore`；明確排除 API 憑證、raw API 回應、41.9 MB CWA ZIP、DuckDB、WAL、`.venv`、臨時 Solara logs 與本次測試輸出。不得使用 `git add .`。

V4.3.1 整合 commit：`ebaa58d813ffbfd8cc315ae33fa57f7d2ca630ba`。

標籤：`v4.3.1`（僅指 V4.2–V4.3.1 整合 commit；不建立虛構的 V4.2 中間標籤）。

歷史快照部署：授權待確認，未提交。

## 9. 剩餘工作

1. 向 CWA 確認 O-B0075-002 之授權與 721 列精簡快照公開部署適用性；確認前不提交資料。
2. 重新啟動最新程式並在瀏覽器逐頁驗證六個頁面。完成手機 viewport、水平溢出、重疊點位及多人 session 測試。
3. 安裝/使用 Docker 可用環境驗證 image build、`PORT` 啟動與乾淨 image 的全頁載入；目前沒有 Docker CLI。
4. 若授權核准，才新增 CSV、離線 initializer、SHA-256/來源說明與 Docker build-time DB 建置，重跑 721/717/日期及 V4.2 等值驗證後，另行明確 stage 必要資料。
5. GitHub push 與 Render 部署均未執行；本報告不代表部署已驗收。六頁 live browser、手機模擬、雙 session 與 live API 驗證目前均未通過驗收，原因是 localhost 前端 bundle 的 CDN DNS 失敗且 API 憑證未設定。

## 10. V4.3.2 本機驗收與版本保存更新（2026-12-29）

使用者回報 390×932 px 手機模擬畫面已驗收導覽兩欄三列、即時海象卡片兩欄、地圖隨容器調整及景點選取。這是使用者提供的本機畫面結果；未提供截圖檔或 `scrollWidth`／`clientWidth` 測量值。320、375、430、768、1280、1920 px viewport，六頁逐頁完整溢出／裁切檢查及真實手機仍列為未驗證。詳見 `reports/v432_responsive_validation.md`。

本次以專題 `.venv` 執行 `python -m unittest discover -s tests -v`，87 項通過；`compileall -q app.py services tests scripts`、`import app` 與 `git diff --check` 通過。這些程式檢查不能代替尚未完成的 viewport 寬度量測或真實手機驗收。

### `Attraction-json.zip` 必要性與授權

- 檔案：`data/raw/Attraction-json.zip`，本機大小 3,016,992 bytes；標準函式庫 `zipfile` 可開啟，`testzip()` 結果為 `None`。它是既有 tracked file，不是 V4.3.2 新增檔案。
- 用途：`tests/extract_attractions.py` 以 ZIP 內的 `AttractionList.json` 重現琉球鄉 CSV 與景點 GeoJSON；Solara 執行時讀取 `data/processed/`，不需要此 ZIP。
- 授權：政府資料開放平臺資料集 7777 的資料資源頁明確標示「政府資料開放授權條款－第1版」及免費，資料提供機關為交通部觀光署；授權條款允許重製、散布、公開傳輸及改作，但使用時須依條款標示資料提供機關及來源。來源：[資料集 7777](https://data.gov.tw/dataset/7777)、[政府資料開放授權條款第1版](https://data.gov.tw/license)。
- 本次提交範圍不包含該 ZIP，也不改變其 Git 追蹤狀態。若日後另行評估移除既有 raw 檔或在新的公開位置再散布，需保留上述來源與授權標示；這不影響本次 V4.3.2 commit。觀光署資料集本身的授權已在官方資料頁明確標示，未列為授權未確認項目。

本次只將必要的程式、README、響應式測試及報告變更列入明確的 staging 清單。API 憑證、原始海象資料、TDX 回應、歷史 DuckDB/WAL、`.venv`、Solara log 與先前測試輸出均不納入。未 push、未部署。
