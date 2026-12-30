# V5.5.0 Snapshot 部署整合驗證

狀態：本機驗收中。沒有建立 commit、沒有 push，也沒有重新部署 Render。

## 結果摘要

- 以 V5.4.1 為基礎，沿用 `services/deployment_snapshots.py`、`services/data_mode.py`、`scripts/build_deployment_snapshots.py` 及現有 Docker multi-stage builder；未新增套件，也沒有改 `app.py`、API service、快取、地圖互動或響應式 CSS。
- 三種固定資料都已實際建立於 `data/deploy_private/`，並列入統一 manifest。既有歷史 CSV 仍為 721 筆，Docker builder 可離線建立 DuckDB。
- 以本機 builder 在暫存目錄完成實際 build：`snapshot_files=3`、`history_rows=721`、`valid_wave_direction=717`、`api_calls=0`。
- 以正式資料路由讀取 builder 輸出，逐一走訪六個頁面；資料來源／Token 服務 mock 為禁止呼叫，六頁未觸發 CWA 海象、CWA 潮汐、TDX 資料或 TDX Token API。此項是服務路由測試，地圖底圖圖磚的瀏覽器網路請求不列入資料 API 計數。
- 完整單元測試 108 項通過；`compileall`、App 匯入、`pip check` 及 `git diff --check` 通過。
- Docker CLI 在本機不可用，Docker image build、容器 smoke test、Render redeploy 及瀏覽器畫面未實測。

## 授權及來源查核

授權是依各產品分別查核，並以官方頁面目前公開列示內容作為 manifest 的 `license_basis`；沒有用「免費」或「免審核」代替授權判斷。

| 部署資料 | 來源對照及授權證據 | 本次 manifest 結論／顯名方式 |
|---|---|---|
| CWA O-B0075-001 | [政府資料開放平臺資料集 122138](https://data.gov.tw/dataset/122138) 的資源項目分別連到 30 天 O-B0075-002 與 48 小時 O-B0075-001，授權方式明列「政府資料開放授權條款－第 1 版」。該條款允許重製、散布、公開傳輸與修改，使用時須依條款顯名。[授權條款](https://data.gov.tw/license)；[CWA O-B0075-001 產品頁](https://opendata.cwa.gov.tw/dataset/observation/O-B0075-001) 另列 CWA 平台使用規範。 | `confirmed`。依 122138 對應的 48 小時資源及 OGL 第 1 版列為公開部署依據；額外保留 CWA 使用規範網址作取用條件參照，未找到與 122138 授權相衝突的產品級再散布限制。頁面顯名中央氣象署、O-B0075-001、資料集 122138、測站 46714D 及固定／非即時狀態。 |
| CWA F-A0021-001 | [政府資料開放平臺資料集 7038](https://data.gov.tw/dataset/7038) 名稱為「潮汐預報－未來 1 個月潮汐預報」，相關網址指向 F-A0021-001，授權明列政府資料開放授權條款第 1 版，更新頻率每日。[CWA F-A0021-001 產品頁](https://opendata.cwa.gov.tw/dataset/forecast/F-A0021-001) 另列氣象資料開放平台使用規範。 | `confirmed`。依 7038 的產品對照及 OGL 第 1 版列為公開部署依據；將 CWA 取用規範獨立記錄，沒有把海象產品授權套用到潮汐產品。頁面顯名中央氣象署、F-A0021-001、資料集 7038、LocationId 10013220 及固定／非即時狀態。 |
| TDX Wave_Watch | [TDX CWA 服務目錄](https://tdx.transportdata.tw/data-service/cwa) 列有 CWA 服務；[TDX 平台說明](https://tdx.transportdata.tw/about/tdx) 說明平台轉化處理成標準資料服務後，依國發會政府資料開放授權條款第 1 版供民間加值使用。此依據是 TDX 對標準化服務的授權聲明；「免審核提供」本身只描述取用程序，不作為授權結論。 | `confirmed`，範圍限定在本次 TDX Wave_Watch 服務回應及其衍生的單一小琉球圖徵。頁面顯名交通部 TDX CWA Wave_Watch、中央氣象署來源、OGL 第 1 版及固定／非即時狀態。KML 更新字串只有「12 月 25 日 16:00」，未推定完整年份或時區。 |

這是依官方公開平台資料集與 TDX 服務授權說明做出的來源判讀，不是機關個別書面法律意見。若維運者收到產品頁、授權條款或機關通知的變更，應重新審核 manifest；任何資料集可單獨從 manifest 移除，不會使其他已核准資料失效。

## 實際部署輸入

每個檔案的 SHA-256 記錄於 `data/deploy_private/deployment_manifest.json`。CWA 原始海象 JSON、CWA 原始潮汐 JSON、原始 TDX ZIP 只讀取作為來源，不會被覆寫；部署輸入是篩選後的版本。

| 部署輸入 | bytes | SHA-256 | 實際核對內容 |
|---|---:|---|---|
| `marine_46714d.json` | 29,506 | `26953774ef36ca0643489b79c5492457602f688a6f381204751d5f44eb80a5ec` | 只保留 `StationID=46714D` 的一個 Location；49 筆觀測的原始值、ISO 時間與缺值字串保留。正式 parser 得到最新觀測 `2026-12-24T23:00:00+08:00`，最新一筆六項值為 0.7 m、6.4 s、180°、3.5 m/s、327°、27.0 °C。 |
| `tide_liuqiu.json` | 18,988 | `5bfcbe52bb8c52c7345a9f9799f44af8b5279904b16b726ad50e75397dd23db8` | 來源 JSON 去除 UTF-8 BOM 並正規化為 UTF-8／末尾換行；解析後 JSON 欄位和值與原始檔完全相同。LocationId `10013220`、114 筆滿／乾潮事件及 `2026-12-25T03:22:00+08:00` 至 `2027-01-25T21:54:00+08:00` 範圍。 |
| `wave_watch_liuqiu.zip` | 21,334 | `ad6cd1e5a75f3cc640bc5485b1cf13bdb6e9fbe443168de588db8acbdab46617` | 維持 ZIP→KMZ→KML。原始 20 個 Placemark 中只移除非小琉球 Placemark，唯一保留圖徵為「小琉球浮標」；原 KML 名稱、描述及經緯度未改，正式 parser 回傳一個匹配。原始高度 0.6 m、週期 7.5 s 及原始狀態文字仍由 parser 讀取；沒有新增 TDX 原始不存在的測站代碼欄位。 |
| `marine_history.csv`（V5.4.0 既有輸入） | 1,106,224 | `542a7fb525043d101d5e9fa92971397dd4022dfea1b59bec56a9442db3df2187` | 721 筆唯一觀測，717 筆有效波向；2026-11-27 23:00 至 2026-12-27 23:00（Asia/Taipei，UTC+08）。此檔未修改。 |
| `marine_history_manifest.json`（既有） | 554 | `6af749776b99840a67e21aadf93ebe9437a06c93b1245b77cd4e67d88abe7d4f` | 核對歷史來源、資料筆數、有效波向與日期範圍；未修改。 |
| `deployment_manifest.json` | 6,261 | `e1b0a1cc06618baed5a52cca2bf2ef057c05b3f972494b25876cb07113a63b35` | 統一列出 history、marine、tide、wave_watch 的獨立授權／來源／時間／SHA 項目。 |

總部署輸入為 1,182,867 bytes（約 1.13 MiB）；Docker runtime 仍只複製 builder 產生的 `data/processed/`，不複製原始 ZIP、CSV 或 API 憑證。實際暫存 builder 產物為三份快照（29,506／18,988／21,334 bytes）、部署 manifest 6,261 bytes、歷史來源 manifest 554 bytes，以及 DuckDB 1,060,864 bytes。以上 DuckDB 是暫存驗證結果，不放在 `data/deploy_private/`、不加入 Git，也不作為 runtime 的手工輸入。

## 歷史資料與 V4.2 回歸核對

使用 V5.4.1 已確認的 CSV 及既有 builder 實際建立暫存 DuckDB。新 DB：721 筆、717 筆有效波向、最早／最晚時間符合既有預期。對原 DB 和新 DB 按 `(station_id, observed_at)` 排序，逐列比較觀測分析欄位 `observed_at_raw`、浪高、週期、波向、風速、風向及海水溫度，結果完全相同；各欄缺值數也相同（依序 4、4、4、27、27、3）。來源 `source_file` 欄將原本工作站絕對路徑正規化為來源檔名，這是 V5.4.1 既有匯出器的隱私處理，沒有改變觀測值或 V4.2 輸入。

以同一分析程式分別從原 DB 與暫存新 DB 查詢全期間有效波向並重算三種取樣尺度，兩份分析結果物件完全相同。有效配對皆為 717；100 m 平均／中位夾角與 V4.2 報告一致：花瓶岩 134.93／135.43°、美人洞 149.06／166.06°、蛤板灣 125.96／142.56°、中澳沙灘 140.73／145.80°、大寮（大福）漁港 35.15／15.56°、厚石裙礁 30.73／14.69°。50 m、200 m 也逐項相同。沒有更動原 DB、CSV、空間分析圖層或分析算法。

## Snapshot／Live 與缺資料行為

| 驗證 | 結果 |
|---|---|
| Docker builder 的實際本機執行（暫存輸出） | 通過：`DEPLOYMENT_SNAPSHOTS=BUILT; CWA/TDX API calls=0; snapshot_files=3; history_rows=721; valid_wave_direction=717`。builder 產生全部三種部署快照及 DuckDB。 |
| Snapshot 六頁資料路由 | 通過：頁面索引 0–5 逐一呼叫正式 `get_page_bundle`；每頁需要的快照皆可從實際 builder 輸出讀取，metadata 的 API／Token 計數都是 0。對 CWA marine、CWA tide、TDX data、TDX token 方法設成一旦呼叫即失敗的 mock，全部未呼叫。 |
| Snapshot 缺資料、不回退 Live | 通過既有單元測試：缺檔回傳 unavailable／缺資料提示與零呼叫計數；CWA／TDX／Token 方法均未呼叫。新加六頁路由測試也通過。 |
| Live 共用 TTL 與分頁按需路由 | 保留既有 service 及 TTL 程式；完整測試包含 Live delegation、TTL、錯誤回退與 Token 快取等檢查。沒有更改 Live code。 |
| Snapshot 時間／非即時標示 | 程式檢查與 parser 實際資料確認通過：海象頁顯示原始觀測時間與「非即時資料」；潮汐頁顯示預報事件範圍與「非即時資料」；長浪頁顯示 KML 原始更新文字與「非即時資料」。全站 Snapshot 提醒也說明快照不即時。 |
| Live／Snapshot 按鈕瀏覽器操作 | 未實測。 |
| 六頁瀏覽器版面、手機與地圖底圖請求 | 未實測；底圖圖磚網路請求與資料 API 是分開計數。 |
| Docker build／Render | 未實測：本機 `docker` 命令不可用；未 push、未部署。 |

## 跨平台 SHA-256 驗證

在 `.gitattributes` 對三份新增快照及既有兩份歷史輸入、統一 manifest 使用 `-text`，避免 Git 自動換行轉換。潮汐衍生 JSON 去除 BOM 後欄位和值與原始內容相同，避免 `git diff --check` 將 BOM 判成首行尾端空白。建立臨時 `GIT_INDEX_FILE`，只加入六份部署輸入至該臨時 index，再用 `git checkout-index` 產生暫存 checkout；沒有改動正式 index、沒有 stage 本次正式工作樹，也沒有 commit。

六份資料的工作樹 raw bytes、臨時 Git blob bytes、模擬 checkout raw bytes之 SHA-256 已逐一比對，全部一致；精確值見部署輸入表。`.gitignore` 及 `.dockerignore` 只新增三個已核准快照白名單，原始資料、原始歷史 ZIP、DuckDB/WAL、`.env`、憑證和 `.venv` 仍排除。`.dockerignore` 也排除報告、測試輸出與原始資料。

## 實際程式驗證

使用專題 Python 3.12.10 `.venv`，設定 `MARINE_DATA_MODE=snapshot`。完整單元測試：

```text
Ran 108 tests in 3.843s
OK
COMPILEALL=OK
APP_IMPORT=OK
No broken requirements found.
DIFF_CHECK=OK
```

`git diff --check` 通過；Git 只提醒部分文字檔工作樹 LF 下次可能轉為 CRLF，六份 SHA 受控輸入因 `-text` 規則已經臨時 Git blob／checkout 實測相同。測試期間既有 Wave Watch 測試曾產生測試用損壞 ZIP 診斷輸出，原始測試輸出落在被忽略的 `data/raw/marine/`；該 ZIP 不在部署白名單，不會送入 Git或 Docker。

## 未完成與限制

- Docker／Render／瀏覽器未實測，不能宣稱雲端已顯示三種快照。需在本機或 CI 有 Docker CLI 的環境執行 build，再在 Render 檢查六頁資料與時間提醒。
- 快照是 2026-12-24 至 2026-12-25 擷取的歷史資料。TDX KML 原始時間本身無完整年份與時區；本專題不推算，也不把快照日期當成觀測時間。
- Live 的額度估算與 TTL 沿用 README／V5.2：海象每 900 秒、潮汐每日、TDX Wave Watch 3600 秒（專案設定值），Token 依 expires_in 快取。Snapshot 服務資料 API 次數為 0；地圖底圖請求不在其中。
- 授權依據已記入逐產品 manifest 和此報告；如要更新快照或平台授權文字改版，需重新核對並重算 SHA。
- 未建立 commit/tag，未 push 或重新部署；等待本機與雲端驗收。
