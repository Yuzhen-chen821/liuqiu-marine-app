# V5.1 歷史資料快照初始化整備

## 目的與授權界線

準備在 Docker builder stage 從已核准 CSV 建立 DuckDB，讓免費 Render image 可帶入固定歷史研究快照。**CWA 歷史資料再散布授權尚待確認，本次未匯出真實 CSV、未建立真實部署 DuckDB、未 push、未重新部署。** 所有初始化測試使用測試程式生成的三筆合成資料，不含真實觀測值。

## 現有資料庫唯讀基線

使用專題 Python 3.12.10 `.venv` 的 DuckDB `read_only=True` 查詢本機資料庫；沒有改寫或匯出資料。

```text
SOURCE_DB_EXISTS=True
SOURCE_DB_BYTES=2371584
BASELINE=(721, 717, 2026-11-27 23:00:00+08:00, 2026-12-27 23:00:00+08:00)
STATIONS=[('46714D',)]
```

目前六個歷史分析頁面及 V4.2 分析程式未修改。由於授權未確認，沒有拿真實 CSV 重建 DB，所以「由 CSV 重建後與既有 721 筆分析結果完全一致」尚未實測；先以合成資料確認 CSV 往返欄位與歷史分析輸出一致。授權核准後須再用真實快照跑 721／717、時間範圍及分析結果比對。

## 初始化資料契約

`services/marine_history_snapshot.py` 定義 17 欄 CSV，涵蓋測站與觀測時間、原始時間字串、六個海象數值、來源產品／檔案／SHA-256／發布時間、匯入批次、逐筆 record hash、原始 JSON payload 及匯入時間。缺值使用明確 `\\N` sentinel，不把缺值轉成 0。

建立 DB 前檢查：

- manifest 必須註記 `license_confirmed: true`，且 CSV SHA-256 相符。
- 測站固定為 46714D；時間須含時區；CSV 欄位完整且沒有重複測站／觀測時間。
- 數值須有限；缺值 sentinel 可保留為 SQL `NULL`；來源產品、來源檔 hash、payload JSON 及逐筆 record hash 均驗證。
- 預設部署預期為 721 列、717 個非空波向，時間範圍 2026-11-27 23:00 至 2026-12-27 23:00（UTC+08）。
- 先在同一資料夾暫存建立 DB，所有檢查通過後才移至目的位置；目的 DB 已存在時拒絕覆寫。

manifest 記錄資料集來源網址、來源產品、快照時間、CSV SHA-256、筆數、有效波向筆數與時間範圍。它只證明輸入檔與檢查值相符；`license_confirmed` 是操作者確認欄，不是本程式替資料授權背書。

## Docker 與 Git 範圍

- `Dockerfile` 改為 builder/runtime multi-stage。Builder 安裝既有依賴、執行初始化命令；runtime 只複製 Python runtime、`app.py`、`services/` 及 `data/processed/`，不複製私有 CSV 或 manifest。
- CSV 與 manifest 預定置於 `data/deploy_private/`。`.gitignore` 排除此目錄；`.dockerignore` 只允許未來經核准的 `marine_history.csv` 與 `marine_history_manifest.json` 進入 build context。原始 ZIP、`.venv`、環境變數檔、測試輸出及本機 DuckDB/WAL 仍排除。
- 沒有 CSV 與 manifest 時，Docker builder 明確輸出 `HISTORY_SNAPSHOT=ABSENT; database not created`，不建立空 DB。App 既有歷史頁會顯示缺少資料庫提示，其餘五頁維持可用；API 服務及快取程式未改。
- 快照存在時，Docker build 會先核對 manifest、hash、721／717 及時間範圍。資料不符會讓 build 失敗，不會默默產生不完整 DB。

授權核准後的本機匯出指令（**本次未執行**）：

```powershell
& .\.venv\Scripts\python.exe scripts/build_marine_history_snapshot.py export `
  --source-db data/processed/marine_history/marine_history.duckdb `
  --csv data/deploy_private/marine_history.csv `
  --manifest data/deploy_private/marine_history_manifest.json `
  --confirm-license
```

只有在使用者已確認 CWA 對公開快照、Git／Docker build context 與網站服務的授權後，才可建立這兩個私有輸入檔並執行 Docker build。未確認授權時，不可建立真實快照或把它們放入公開 image。

## 實際測試結果

使用 `.venv` Python 3.12.10 執行 `tests/test_marine_history_snapshot.py`：

```text
Ran 93 tests in 3.911s
OK
```

完整測試包含六項新快照測試；六項快照測試單獨執行亦通過（`Ran 6 tests in 1.513s — OK`）。完整測試另外包括既有歷史分析、空資料庫提示、空間分析、地圖互動及三組 API 服務測試。

新增快照測試涵蓋：

1. 匯出前要求明確授權確認，未確認時不產生 CSV／manifest。
2. 三筆合成觀測（兩筆有效波向）完整匯出及重建，DuckDB 所有 17 欄與合成來源 DB 相等，歷史分析結果亦一致。
3. CSV 被改動時 SHA-256 檢查阻止建立 DB。
4. CSV 與 manifest 均不存在時 optional 模式不建立空 DB。
5. manifest 未確認授權時拒絕建置。
6. 目的 DB 已存在時拒絕覆寫。

其他實際檢查：

```text
COMPILEALL=PASS
APP_IMPORT=OK
HISTORY_SNAPSHOT=ABSENT; database not created
No broken requirements found.
GIT_DIFF_CHECK=PASS
```

`build --optional` 在沒有 CSV／manifest 的狀態下實際執行，沒有建立空 DB。Docker CLI 在目前工作環境未安裝，因此 Docker context pattern、multi-stage image build 與容器 smoke test **未實測**。

## 尚未完成

- CWA 對 O-B0075-002 及其精簡歷史快照可否公開再散布的授權確認仍未完成。
- 真實 CSV 匯出、真實 721 列重建、V4.2 既有分析逐值比對及正式 manifest 尚未執行。
- Docker build／runtime container 尚未實測；Render 尚未重新部署。
- API credentials、即時資料服務及原有五個頁面的程式未修改。
