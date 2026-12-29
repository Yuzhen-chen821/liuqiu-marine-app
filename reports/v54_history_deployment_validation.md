# V5.4 歷史海象資料部署驗證

狀態：本機驗收完成，尚未 commit、push 或重新部署 Render。以 V5.3.0 的離線 CSV→DuckDB builder 為基礎，允許已核准的 `history` 單獨進入部署包。沒有修改歷史分析算法、API 端點、TTL、地圖互動或手機版 CSS。

## 授權與來源鏈

政府資料開放平臺[資料集 122138「海象監測資料」](https://data.gov.tw/dataset/122138)列出兩個資源：30 天浮標站與潮位站海況監測資料連至 CWA O-B0075-002，48 小時資料連至 O-B0075-001；資料集授權欄明列[政府資料開放授權條款－第 1 版](https://data.gov.tw/license)。該條款第二條第一項允許重製、散布、公開傳輸、編輯及改作，第三條第二項要求明確標示來源聲明。這支持以 O-B0075-002 產生精簡 CSV、在 Docker build 中初始化 DuckDB，並將該衍生資料公開部署；來源標示已寫入兩份 manifest 及歷史頁面。

官方資料頁同時寫有一般「每 4 小時」更新頻率，備註又稱 30 天產品「每日更新」。這是更新頻率描述差異，本次採用固定歷史研究快照，並未依該頻率輪詢或更新資料。

來源鏈由本機唯讀 DuckDB 實際查得：46714D 共 721 列，所有列的 `source_product_code` 都是 O-B0075-002，且只有一個 `source_file_sha256`。該值為 `bcf236717887d60f0e50908ae59df6877f5c19a761506306fbe636d3951afa41`，與本機 `data/raw/marine_history/O-B0075-002.zip`（41,944,095 bytes）重新計算的 SHA-256 相同。保留資料沒有混入 O-B0075-001 或其他產品。

核對過的資料集授權欄已明確指定 OGL 第 1 版；在檢視的資料集與授權頁中，沒有發現另一項禁止該資料重製或公開傳輸的產品級條件。CWA API 的會員存取與用量規則屬取得服務條件，本次 build 不呼叫 API，也不使用 API Key。潮汐、即時海象 O-B0075-001 及 TDX Wave_Watch 的授權並未由本次結果推論。

### 公開顯名文字

「資料來源：交通部中央氣象署，2026 年海象監測資料 O-B0075-002（30 天浮標站與潮位站海況監測資料），小琉球浮標 46714D，觀測期間 2026-11-27 至 2026-12-27；政府資料開放平臺資料集 122138，依政府資料開放授權條款第 1 版使用。」

## 匯出與部署輸入

使用既有 `scripts/build_marine_history_snapshot.py export --confirm-license` 從本機 DuckDB 唯讀匯出；沒有修改來源 DB、ZIP 或觀測值。CSV 保留原始觀測時間、數值、缺值及可追溯欄位；來源檔路徑正規化為 basename，避免散布工作站絕對路徑。

| Docker builder 輸入 | bytes | SHA-256 | 內容 |
|---|---:|---|---|
| `data/deploy_private/marine_history.csv` | 1,106,224 | `542a7fb525043d101d5e9fa92971397dd4022dfea1b59bec56a9442db3df2187` | 721 筆 46714D；缺值使用明確 null marker `\N`，未改填 0 |
| `data/deploy_private/marine_history_manifest.json` | 571 | `fccdf62516d2410fdf5650b4377a075c87afad5951eee0b26a135d6e208c88b1` | 來源產品、期間、筆數、授權旗標與 CSV 雜湊 |
| `data/deploy_private/deployment_manifest.json` | 1,749 | `6c4843720bce9844cc7fb3970099b6beaa5bde6314ad5292760be9a360fa8713` | 僅含 `history`；授權依據、顯名文字、來源 URL 與兩層雜湊 |
| **歷史部署輸入合計** | **1,108,544** | — | 未包含原始 ZIP 或來源 DuckDB |

部署 manifest 的來源產品 URL 為 `https://opendata.cwa.gov.tw/dataset/observation/O-B0075-002`。資料集 122138 與授權 URL 也保留在 manifest 中。原始 ZIP（41,944,095 bytes）、本機來源 DuckDB（2,371,584 bytes）、WAL、`.env`、`.venv` 及其他即時快照不在 Docker 輸入白名單內。CSV 只供 builder 使用；runtime stage 僅複製 `/app/data/processed/` 中建好的 DuckDB 與來源 manifest，不複製 CSV。

## 實際離線建置與資料驗證

使用專題 `.venv` 執行既有 builder，將輸出寫至系統暫存目錄，避免覆寫專案的 DuckDB：

```text
HISTORY_DB_CREATED=True station=46714D rows=721 valid_wave_direction=717 csv_sha256=542a7fb525043d101d5e9fa92971397dd4022dfea1b59bec56a9442db3df2187
DEPLOYMENT_SNAPSHOTS=BUILT; CWA/TDX API calls=0; snapshot_files=0; history_rows=721; valid_wave_direction=717
BUILT_DB_BYTES=1060864
BUILT_DB_RECORDS=721
BUILT_DB_UNIQUE_STATION_TIME=721
BUILT_DB_VALID_WAVE_DIRECTION=717
BUILT_DB_RANGE=2026-11-27 23:00:00+08:00 2026-12-27 23:00:00+08:00
V42_ANALYSIS_EQUAL=True
SCALE_50_SITES=6; ANGLES_PER_SITE=[717]
SCALE_100_SITES=6; ANGLES_PER_SITE=[717]
SCALE_200_SITES=6; ANGLES_PER_SITE=[717]
```

建好的 DuckDB 使用唯讀連線查驗；`(station_id, observed_at)` 唯一鍵數 721、有效波向 717，期間為 Asia/Taipei（UTC+08）2026-11-27 23:00 至 2026-12-27 23:00。以 `load_analysis` 對來源 DB 與暫存建置 DB 逐值比較，V4.2 全期間輸出完全相等：50、100、200 m 三種尺度各六個景點，每景點 717 筆角度。沒有 API 或 Token 請求。建置目錄只產生兩份 manifest，沒有 CWA、潮汐或 TDX snapshot。

歷史頁透過固定的唯讀 DuckDB 路徑載入資料，不依 Live／Snapshot 模式改讀其他來源；`services/data_mode.py` 的歷史頁資料需求為空 tuple。既有測試 `test_cache_reuses_range_result_and_history_calls_are_api_isolated` 將 CWA 海象、CWA 潮汐及 TDX 服務 mock 成呼叫即失敗，歷史查詢仍成功；因此該頁不觸發即時 API。此項由程式與單元測試驗證，Render 雲端頁面尚未驗收。

完整單元測試：`python -m unittest discover -s tests -p 'test_*.py' -v`，實際 **106 tests passed**。另執行 `python -m compileall -q app.py services scripts tests`（通過）、`python -c 'import app'`（通過）及 `python -m pip check`（`No broken requirements found.`）。

## Git 與 Docker 範圍

`.gitignore` 及 `.dockerignore` 僅對 `deployment_manifest.json`、`marine_history.csv`、`marine_history_manifest.json` 加白名單。已檢查來源 ZIP、DuckDB、WAL、`.venv`、`.env` 均仍被排除。四個舊 Solara／測試輸出沒有加入白名單。測試過程可能輸出一份 TDX 測試 ZIP 到已排除的 `data/raw/marine/`，它不是部署輸入，也不在本次版本檔案範圍。

本機的 `docker` CLI 未找到。因此 Docker image build、runtime container 內檔案清單與唯讀查詢、Render build/start 及雲端畫面都**未實測**。目前已實測的是同一個 Dockerfile builder 所執行的 Python build script、CSV 完整性與 DuckDB 輸出；這不能替代 Docker 或 Render 驗收。本次沒有 commit、push 或重新部署。

## 待辦與範圍界線

- 在可用 Docker 的環境實際建置 image，確認 runtime 含 DuckDB、缺少其他三組快照仍可啟動，並完成六頁瀏覽器驗收。
- 重新部署 Render 前，再檢查實際 Git staged diff 與 `.dockerignore` context。
- CWA O-B0075-001、F-A0021-001 及 TDX Wave_Watch 仍需各自確認公開部署授權；它們沒有列入本次 manifest 或部署輸入，不會阻擋 history-only builder。
