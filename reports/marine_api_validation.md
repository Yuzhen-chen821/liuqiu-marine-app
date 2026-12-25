# V2.1 即時海象監測實作與驗證

## 實作項目

- `services/marine_api.py` 使用 `CWA_API_KEY` 呼叫中央氣象署 O-B0075-001，只處理小琉球浮標 `46714D`。
- API 回應驗證接受 `Success`／`success`、`Records`／`records`，並正確接受布林 `true` 與字串 `"true"`。需找到目標測站和至少一筆可解析時間的觀測，才回傳海象資料。觀測按時間排序取最新筆。
- 六個欄位依原始回應解析：浪高 m、週期 s、波向度數及方位、風速 m/s、風向度數及方位、海水溫度 °C。None、空字串、`None`、`null`、`-`、`--`、`n/a`、`na` 會顯示為暫無資料，不轉成零。
- 模組共用快取 TTL 為 900 秒。鎖涵蓋請求程序，避免同一 Python 程序的多個使用者同時重複更新。快取過期後若 API 失敗，保留最近成功資料並標示過期；失敗後 900 秒內不自動重試，手動更新可強制重試。
- 呼叫計數區分 `attempts`、`http_responses`、`successful_parses`、`skipped`。授權碼不會寫入報告或程式碼；HTTP 錯誤顯示前會遮蔽 URL 中的 Authorization 值。
- `app.py` 保留原靜態地圖、景點選單和圖層，新增六張海象卡、觀測時間、最後成功擷取時間、狀態、來源及手動更新按鈕。

## 環境

- Python：3.12.10
- 執行檔：`C:\大四上\地理資訊系統運用程式\期末報告資料\liuqiu-marine-app\.venv\Scripts\python.exe`
- Solara 1.62.1、Leafmap 0.63.1、ipyleaflet 0.20.0，均為原 `requirements.txt` 指定版本。沒有新增或升級直接依賴。
- `.gitignore` 已包含 `.venv/` 及 `.env`。
- 沒有修改 HW04 虛擬環境。

## 實際檢查結果

### 使用既有原始快照解析（離線）

以 `tests/test_marine_service.py` 讀取 `data/raw/marine/20261224_235701/O-B0075-001.json`。此測試驗證的是已保存快照，不代表本次即時 API 成功。

快照可解析 `46714D` 的 49 筆觀測，最新時間為 `2026-12-24T23:00:00+08:00`。六項實際快照值如下：

| 欄位 | 快照值 | 單位／方位 |
|---|---:|---|
| 浪高 | 0.7 | m |
| 波浪週期 | 6.4 | s |
| 波向 | 180.0（S） | 度 |
| 風速 | 3.5 | m/s |
| 風向 | 327.0（NNW） | 度 |
| 海水溫度 | 27.0 | °C |

以上是 2026-12-24 快照資料，不應被視為現在的即時觀測。

### 本次命令輸出

`python -m unittest tests.test_marine_service -v`：

```text
test_cache_shared_and_manual_force ... ok
test_concurrent_requests_single_flight ... ok
test_failure_preserves_stale_data ... ok
test_parse_latest_actual_snapshot ... ok
test_ttl_expiry_and_failure_retry_backoff ... ok
test_success_string_and_lowercase_envelope_keys ... ok
Ran 6 tests (final run; see `reports/marine_service_tests_v21.txt`)
OK
```

測試涵蓋快照解析、共用快取、手動強制更新、同程序併發只送一次、TTL 到期、失敗保留舊值及失敗重試節流。手動更新由測試呼叫 `force_refresh=True` 驗證；沒有實際對線上 API 發送手動更新。

`python -m py_compile app.py services/marine_api.py tests/test_marine_api.py`：`PY_COMPILE_EXIT=0`。

`import app`：`APP_IMPORT=OK`，靜態 GeoJSON 筆數 `DATA_COUNTS 6 1 2`。

套件版本輸出：`3.12.10`、`1.62.1 0.63.1 0.20.0`。

### 即時 API 測試

本 Codex 執行程序沒有繼承使用者本機的金鑰。實際執行 `tests/test_marine_api.py` 輸出：

```text
DATASET=O-B0075-001
CWA_API_KEY_SET=False
SKIPPED=missing CWA_API_KEY
COUNTS={'attempts': 0, 'http_responses': 0, 'successful_parses': 0, 'skipped': 1}
```

因此本次沒有即時 HTTP 回應，沒有把既有快照或使用者先前的 API 測試結果冒充成本次即時值。使用者先前提供的成功測試紀錄為 HTTP 200、JSON 1,769,464 bytes、API success true、找到 46714D、49 筆、最新時間 `2026-12-24T23:00:00+08:00`；它是既有測試證據，並非本次重新連線。

### Solara 啟動

使用專題 Python 執行 `python -m solara run app.py --host 127.0.0.1 --port 8767`，終端顯示 `Solara server is starting at http://127.0.0.1:8767`。服務啟動時 Solara 嘗試從 jsdelivr 載入前端 CSS／JS，但本執行環境 DNS 無法解析 `cdn.jsdelivr.net`（`NameResolutionError`）。因此此處未能完成瀏覽器互動、地圖瓦片載入、切換十次、手機版畫面或多瀏覽器使用者狀態的實際目視驗收；伺服器測試使用 8767，沒有占用或啟動 8766。

## 驗證項目狀態

| 項目 | 結果 |
|---|---|
| Success／success 與字串／布林 true 相容 | 通過程式實作；快照解析測試通過 |
| 46714D 及最新觀測時間篩選 | 通過快照離線測試；本次線上重測未執行 |
| 六欄位實際快照值解析及缺值 | 快照解析通過；目前即時值未確認 |
| 900 秒快取、手動強制更新 | 通過單元測試 |
| 同程序多使用者共用快取、併發去重 | 通過五個並行工作者單元測試；未以兩個瀏覽器連線目視驗證 |
| API 失敗後舊值及過期狀態 | 通過模擬失敗單元測試 |
| 靜態景點切換不增加 API 呼叫 | 由共享快取和模組測試驗證；未在瀏覽器手動連切十次 |
| Web App Python 啟動／匯入 | 通過匯入及 Solara server 啟動訊息 |
| 完整頁面及手機版視覺 | 未測：前端 CDN DNS 失敗 |
| 即時 API HTTP／JSON 驗證 | 未測：本執行程序缺少 `CWA_API_KEY` |

## 本機重測指令

在已設定金鑰的 PowerShell 工作階段執行，勿把金鑰貼入聊天、報告或程式：

```powershell
$env:CWA_API_KEY = "你的中央氣象署 API 金鑰"
Set-Location 'C:\大四上\地理資訊系統運用程式\期末報告資料\liuqiu-marine-app'
.\.venv\Scripts\python.exe tests\test_marine_api.py
.\.venv\Scripts\python.exe -m solara run app.py --host 127.0.0.1 --port 8767
```

## V2.2 待辦

- O-B0076-001 目前曾回 HTTP 404，尚待重新確認有效端點與測站資料。
- F-A0021-001 尚未確認是否提供琉球相關潮汐資料。
- TDX Wave_Watch 尚未完成測試。

以上不阻擋 V2.1 O-B0075-001 功能；本版沒有實作安全分級、輪詢或 DuckDB。

## V2.1 App 覆蓋檢查與恢復紀錄

2026-12-25 重新檢查磁碟時，發現當時的 `app.py` 是 V1 內容：沒有匯入 `services.marine_api`、沒有海象卡片或手動更新按鈕，雖然本報告、服務模組和測試仍有 V2.1 內容。因此無金鑰時卡片不顯示不是原因；實際原因是 App 檔案內容不含 V2.1。由於專案目錄沒有 `.git`，也沒有可用的編輯器歷史，本次無法確認是手動儲存或其他操作覆蓋。

已在 `app.py` 恢復 V2.1 海象區塊，並保留目前磁碟上的景點地圖、6/1/2 點位圖層及資訊區。卡片在 `data=None` 時仍建立，六欄均顯示「暫無資料」。選單項目使用中文標題及原 Attraction ID 作為 value；地圖控制實測為一個 FullScreenControl、一個 ScaleControl、零個 DrawControl。

恢復後實測：專題 Python 3.12.10 `py_compile` exit 0；既有 6 項 `tests.test_marine_service` 全數通過；App 匯入路徑為 `C:\大四上\地理資訊系統運用程式\期末報告資料\liuqiu-marine-app\app.py`；GeoJSON 筆數為 6、1、2；`show_value(None, "m")` 結果為「暫無資料」。本次仍沒有可用 `CWA_API_KEY`，即時資料未測。

從目前 Codex 工作階段查詢 8769 沒有回報監聽程序，且系統拒絕讀取 Windows CIM 程序命令列；因此無法確認使用者先前開啟的 Solara 程序實際載入路徑。可用下方指定專題目錄與 `.venv` 的指令確保啟動正確版本。

## V2.1 本機驗收紀錄（使用者提供）

使用者確認本機 Python 3.12.10 啟動的 V2.1 已完成核心功能驗收：中央氣象署 O-B0075-001 連線成功；六項海象資訊正常顯示；2026-12-25 10:00 浮標觀測資料成功取得。手動更新前 API 呼叫計數為 2，更新後為 3；最後成功擷取時間由 10:48:33 更新為 10:50:49；連續切換景點後計數仍為 3。中文景點選單與資訊區正常。

手機版及真實多人使用測試尚未完成，**未標示通過**。上述即時觀測與呼叫結果為使用者本機實測回報，不是本次 Codex 工作階段重新呼叫 API 的結果。

## 本機 Git 封存前資料與敏感資訊檢查

- `data/raw/Attraction-json.zip` 為 3,016,992 bytes。交通部觀光署在政府資料開放平臺「景點－觀光資訊資料庫」頁標示政府資料開放授權條款第 1 版；使用時須標示資料提供機關與來源。此 ZIP 對景點擷取程式有用，大小適合本機 Git 封存，因此納入。
- CWA 原始回應為 1,782,063 bytes、1,769,464 bytes 及 620 bytes。O-B0075-001 資料頁目前標示「氣象資料開放平台使用規範」，不是上述觀光署授權條款；本次無法核實原始快照再散布條件。三個檔案保留在使用者本機，全部由 `.gitignore` 排除，不納入 commit。
- 單元測試已改用程式內的小型結構測試夾具，不再依賴被排除的 CWA 快照；夾具只驗證解析邏輯，不能作為海象資料。
- `.gitignore` 排除 `.venv/`、`.env`、`.env.*`（保留可選 `.env.example`）、Python 快取、`.cache/` 及 `data/raw/marine` JSON。專案沒有放入 CWA API Key、TDX Client ID／Secret 或 token；CWA 金鑰仍只由程序環境變數提供。
- 觀光署 ZIP、處理後 GeoJSON／CSV 與報告具來源標示。CWA 原始 JSON 不提交，並非因其中發現 API Key，而是避免在未確認平台規範下散布原始回應。
