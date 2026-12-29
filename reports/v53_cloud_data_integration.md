# V5.3 雲端資料整合準備

狀態：本機整備中；未 push、未重新部署。真實快照及歷史觀測均未匯出或複製到部署目錄。

## 授權待確認事項

| 資料 | 官方頁面目前列示內容 | 部署／再散布結論 |
|---|---|---|
| CWA O-B0075-001，48 小時海象監測 | 授權方式為「氣象資料開放平臺使用規範」，授權說明連至 CWA rules | 尚未確認將篩選後 JSON 放進公開 Render Docker image 是否符合條款；待 CWA 明確答覆 |
| CWA F-A0021-001，琉球鄉潮汐預報 | 官方資料頁提供未來一個月潮汐預報；本次頁面擷取未能確認其產品級授權欄位／再散布範圍 | 待確認；不得由 O-B0075 產品條款類推 |
| TDX CWA Wave Watch | TDX CWA 服務目錄標示「免審核提供資料」；TDX 平台說明一般平台轉化服務採政府資料開放授權條款第 1 版 | 「免審核」是取用審核狀態，不等於此 Wave_Watch ZIP 快照已獲准公開再散布；待確認個別產品及來源機關條款、標示要求 |
| 721 筆歷史資料（O-B0075-001／002） | O-B0075-002 產品頁列示「氣象資料開放平臺使用規範」；政府資料開放平臺 122138 的授權標示與 CWA 產品頁呈現的條款不同 | 尚未確認以 CSV 精簡後公開部署、再散布原始欄位及 `raw_payload_json` 的適用授權；整份 CSV 不匯出 |

官方參考：[O-B0075-001](https://opendata.cwa.gov.tw/dataset/all/O-B0075-001)、[O-B0075-002](https://opendata.cwa.gov.tw/dataset/all/O-B0075-002)、[F-A0021-001](https://opendata.cwa.gov.tw/dataset/forecast/F-A0021-001)、[CWA 使用規範](https://opendata.cwa.gov.tw/about/rules)、[TDX CWA 服務](https://tdx.transportdata.tw/data-service/cwa)、[TDX 平台說明](https://tdx.transportdata.tw/about/tdx)、[政府資料開放平臺 122138](https://data.gov.tw/dataset/122138)。本次未把一般平台政策推定為每個產品的再散布許可；建議向 CWA／TDX 以產品代碼、篩選欄位、快照檔案格式、公開 Docker image、網站展示及必要來源標示方式提出書面確認。

## 本機資料盤點

資料夾：`data/raw/marine/`（以下為唯讀盤點，沒有改寫檔案）。

| 實際檔案 | bytes | 用途／解析狀態 |
|---|---:|---|
| `20261224_235701/O-B0075-001.json` | 1,782,063 | CWA 48 小時海象快照；解析到 46714D，最新觀測 2026-12-24 23:00 +08 |
| `cwa_buoy_observation.json` | 1,769,464 | CWA 海象 JSON 舊快照；可供本機 snapshot loader 使用 |
| `20261225_142735/F-A0021-001.json` | 18,992 | CWA 琉球鄉潮汐快照；LocationId 10013220，114 個事件，2026-12-25 至 2027-01-25 |
| `cwa_tide_forecast.json` | 620 | 舊小檔案；不是可用的琉球鄉潮汐正式快照，不列為部署候選 |
| `tdx_wave_watch_20261225T090734594812Z.zip` | 28,516 | TDX ZIP/KMZ/KML；20 個 Point，含小琉球浮標名稱比對結果 |
| `data/raw/marine_history/O-B0075-002.zip` | 41,944,095 | CWA 30 天原始下載；保留在 raw，Git／Docker 排除，沒有解壓或匯出 |

本機 `data/processed/marine_history/marine_history.duckdb` 為 2,371,584 bytes。唯讀 SQL 檢查為 721 筆、其中 717 筆 `wave_direction_deg` 非空；觀測範圍 2026-11-27 23:00 至 2026-12-27 23:00（Asia/Taipei）。此資料庫已被 Git 與 Docker 排除。沒有匯出 CSV，亦未用實際 721 筆測試新建置流程，因授權尚未確認。

## V5.3 檔案與建置流程

- 新增 `services/deployment_snapshots.py`：要求四類資料逐項授權確認、來源資訊及 SHA-256；解析海象、潮汐、TDX 資料並核對 46714D／10013220／小琉球圖徵；不呼叫 API。歷史 CSV 再交由 V5.1 initializer 檢查既有 schema、內部 manifest、重複時間、記錄 hash 及預期 721／717／日期範圍。
- 新增 `scripts/build_deployment_snapshots.py`，Docker builder 執行 `--optional`。完全沒有私有輸入時會明確略過、不建立空資料；若有輸入但缺 manifest、授權 pending、雜湊錯誤或資料解析失敗，build 會停止。
- 私有輸入位置：`data/deploy_private/`（Git ignore）。範例 schema：`docs/deployment_manifest.example.json`。目前此輸入目錄及真實部署 manifest 均不存在。
- 經完整驗證後的三個靜態檔、統一來源 manifest 及歷史來源 manifest 輸出到 `data/processed/deployment_snapshots/`，DuckDB 輸出到既有歷史 DB 路徑；原始歷史 CSV 不複製進 runtime image。這些 build 輸出也由 Git 排除；Docker builder 只有在輸入通過 gate 後才建立 image 內容。
- `services/data_mode.py` 優先查標準化部署快照，其次本機原始快照。Snapshot 路徑只讀檔；缺檔不會回退 Live，也不呼叫 API／Token。
- 歷史頁缺 DB 會顯示一般使用者提示；資料庫錯誤不再把主機絕對路徑送到頁面。

## 尚未允許進入部署目錄的檔案

目前下列資料均未複製至 `data/deploy_private/`、`data/processed/deployment_snapshots/`，也未進入 Docker image：上述 3 份真實 CWA／TDX 快照、原始海象與潮汐 JSON、TDX ZIP，以及 721 筆真實歷史 DuckDB／任何其 CSV 匯出。未確認授權時不以 manifest 填寫 `confirmed` 來繞過 gate。

Git 追蹤清單另有既存 `data/raw/Attraction-json.zip`（觀光署景點來源 ZIP）。本次未修改該檔或改寫歷史；`.dockerignore` 排除整個 `data/raw/`，因此不進本次 Docker image。其既有 GitHub 歷史授權審查不屬於 V5.3 新資料，仍應另行確認。

## 驗證結果

以下為本機專題 Python 3.12.10 `.venv` 的實際結果。測試只使用 TemporaryDirectory 內合成 CWA／TDX fixture 與合成歷史 CSV；沒有將現有真實原始資料餵入部署流程。

| 項目 | 結果 |
|---|---|
| 合成資料下授權 pending gate | 通過：pending 會拒絕建立；輸出目錄與 DB 均不存在 |
| 合成三快照 + 合成歷史 CSV 離線建立 | 通過：標準檔名三份快照完成解析及輸出；合成歷史資料列數、有效波向與輸入 DB 一致 |
| SHA-256 修改檢查 | 通過：修改潮汐 fixture 後拒絕建立，輸出目錄與 DB 均不存在 |
| Snapshot 路由及無 API 呼叫 | 通過：缺輸入 optional 模式輸出 `DEPLOYMENT_SNAPSHOTS=ABSENT; API calls=0; history database not created`；測試 mock 封鎖 CWA、TDX 與 Token 請求 |
| 全部單元測試 | 通過：`Ran 105 tests in 3.137s — OK`（V5.3 新增 4 項整合測試，另新增 1 項部署檔名路由測試） |
| compile、app import、pip check | 通過：`COMPILEALL=OK`、`APP_IMPORT=OK`、`No broken requirements found.` |
| `git diff --check` | 通過；僅有 Git 對 LF／CRLF 的工作目錄提醒，沒有 whitespace error |
| Docker image build／container 啟動 | 未測；目前環境找不到 Docker CLI（`docker` 不是可辨識命令） |
| 六頁瀏覽器畫面 | 本次未重新做瀏覽器驗收；`app.py` 未改動，完整單元測試及 import 通過，但不以此冒充瀏覽器驗收 |
| Render redeploy、實際雲端資料呈現 | 未測；本次明確不部署 |

完整測試的真實資料回歸亦通過，包含既有歷史資料完整期間測試；本次沒有改寫 DuckDB。新的 deployment builder 預設要求 721 筆、717 筆有效波向及原日期範圍，合成測試覆蓋自訂小型測試筆數，避免偽造 721 筆驗收。原本 721 筆真實 DB 只由既有唯讀測試查詢，沒有匯出或重建。

命令結果摘要：

```text
Ran 105 tests in 3.137s
OK
COMPILEALL=OK
APP_IMPORT=OK
No broken requirements found.
DEPLOYMENT_SNAPSHOTS=ABSENT; API calls=0; history database not created
DIFF_CHECK=OK
Docker CLI: unavailable
```

## 研究與部署限制

這些快照是固定歷史版本，不是自動更新。TDX KML 更新字串不一定含完整年份與時區；manifest `retrieved_at` 只記本次檔案取得時間，不代替產品觀測／發布時間。將來三份即時頁快照與歷史 DB 應各自顯示來源與觀測／發布時間，不能把 build 時間標成觀測時間。免費 Render 檔案系統不可作長期資料寫入；本流程是 image build 固定資料，不提供背景更新或持久磁碟。
