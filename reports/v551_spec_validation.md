# V5.5.1 最終規格修正驗證

狀態：本機程式與單元測試驗證完成；尚未 commit、push、Docker build 或重新部署。

## 本次修正

- `services/wave_watch_api.py` 的正式 HTTP 請求現在送出 `Accept-Encoding: gzip`。回應依 `Content-Encoding` 解碼；保留未壓縮 ZIP；遇到已被 HTTP client 解開但仍帶 gzip header 的 ZIP 時不重複解壓。解壓採串流讀取並套用 20 MiB 上限，拒絕巢狀 gzip、多層 encoding 與不支援的 encoding。
- gzip 程式支援不代表 Wave Watch 真實端點一定會回 gzip。本次未設定 TDX 憑證、未發送線上請求，也沒有新回應 header；端點是否回傳 `Content-Encoding: gzip` 仍未確認。
- Wave Watch 的 `$select` 沒有產品級官方參數文件或本機實際請求證據，沒有加入 query parameter，也不宣稱符合此項。TDX 通用 OData 建議不能推論此 ZIP/KMZ 產品端點支援 `$select`。
- `services/data_mode.py` 現在分開提供 `snapshot_retrieved_at`、`snapshot_file_modified_at` 及時間來源。優先從部署 `deployment_manifest.json` 讀取該資料集的 `retrieved_at`；缺少或格式無效時不把 mtime 當作擷取時間。
- Snapshot 首頁分開標示海象觀測時間、潮汐預報有效時間、長浪原始更新時間、來源擷取時間，以及（若 manifest 未提供擷取時間）檔案修改時間。長浪頁亦分列 manifest 擷取時間與檔案修改時間。
- README 已修正 V4.0、V5.4 與 V5.5 的歷史／部署說明矛盾，並把 HTTP 請求估算和尚無產品級依據的 TDX 點數估算分開陳述。

## 檢查結果

| 項目 | 證據 | 結果 |
|---|---|---|
| 正式 HTTP gzip 路徑 | `tests/test_wave_watch_service.py`：gzip 壓縮 ZIP 由正式 `_request_archive` 呼叫路徑解碼，並檢查送出的 `Accept-Encoding: gzip` | 通過（mock HTTP response） |
| 未壓縮 ZIP 相容性 | 正常 identity response 與帶 gzip header、body 已是 ZIP 的 client 預解壓情境 | 通過 |
| 重複／多層解壓防護 | 巢狀 gzip 會被拒絕；ZIP magic 不再進行 gzip 解壓 | 通過 |
| 解壓大小限制 | 解壓讀取最多 `MAX_RESPONSE_BYTES + 1`，超限即拒絕 | 程式檢查；沒有另跑超大實際 HTTP fixture |
| Snapshot manifest 時間 | `tests/test_data_mode.py`：manifest `retrieved_at` 優先且與 mtime 分欄 | 通過 |
| Snapshot 沒有 manifest | parser 回傳 `snapshot_retrieved_at=None`，mtime 標記為 `file_mtime_only` | 通過 |
| UI 時間文案 | `tests/test_snapshot_time_display.py`：manifest、mtime fallback、兩者皆缺 | 通過 |
| 真實 Wave Watch gzip response | 本次沒有 TDX 憑證，沒有發送線上 request | 未測；不推定端點回 gzip |
| Wave Watch `$select` | 無端點 schema 或實際參數測試 | 未確認；未加入、不宣稱符合 |
| Render 502 根因 | 沒有本次 Build Logs／Runtime Logs | 未確認；不推定根因 |
| GIS 分析與歷史資料 | 未修改空間分析服務或資料；本機 DuckDB 唯讀核對仍為 721 筆唯一紀錄、717 筆有效波向，期間 2026-11-27 23:00 至 2026-12-27 23:00（UTC+08） | 未變更；單元測試通過 |

## 本機執行結果

- Python：專題 `.venv`（Python 3.12.10）。
- 完整測試（本次重新執行）：`python -m unittest discover -s tests -v`，**118 項通過**（5.543 秒，exit 0）。
- 語法：`python -m compileall -q app.py services tests scripts`，exit 0。
- App 匯入：`import app`，`APP_IMPORT=OK`。
- 依賴：`python -m pip check`，`No broken requirements found.`。
- Patch：`git diff --check`，exit 0。
- 本次沒有執行 CWA／TDX API、Docker 或 Render。

## 本機瀏覽器驗收嘗試

- 以專題 `.venv`、`MARINE_DATA_MODE=snapshot` 啟動 Solara。8796 首次啟動回報 Windows `WinError 10048`；改用 8797／8798 後，命令僅輸出 server starting，Chrome 對 `http://127.0.0.1:8796` 與 `http://127.0.0.1:8797` 均回報 `ERR_CONNECTION_TIMED_OUT`，PowerShell HTTP 探測也逾時，且未觀察到可用的監聽程序。
- 使用者其後於自己的電腦完成 V5.5.1 本機瀏覽器驗收，回報**六大功能頁面及 Live／Snapshot 模式切換皆正常**。此為使用者提供的驗收結果；本工作階段未能連線到 Solara，因此沒有自行取得瀏覽器截圖或 DOM 證據。
- 本工作階段的 Solara 啟動嘗試已停止；未更動 8769 等其他連接埠的使用者程序。

## 修改範圍與 Git 狀態

本次程式／文件修改為 `services/wave_watch_api.py`、`services/data_mode.py`、`app.py`、`tests/test_wave_watch_service.py`、`tests/test_data_mode.py`、新增的 `tests/test_snapshot_time_display.py`、`README.md` 與本報告。沒有修改 `Dockerfile`、requirements、GeoJSON、歷史 CSV／DuckDB 或空間分析程式。沒有 staged 檔案、commit、push 或部署。原工作目錄中 V5.6 WRF 研究檔與舊測試輸出仍是未追蹤檔案，本次沒有納入或修改。

## Render 502

沒有 Runtime Logs 或 Build Logs，因此目前不能判定 502 根因。可驗證的設定是 Docker CMD 綁定 `0.0.0.0` 並使用 `${PORT:-7860}`。待查方向包括 builder manifest／hash 驗證失敗、Solara 程序啟動或 import error、Render 記憶體限制，以及 Live 首頁同步等待外部 API。這些是待查假設，不是已證實原因。缺快照或缺 API 憑證依現有路由應顯示缺資料／未設定狀態，不能僅據此判定為 502。

## 未完成事項

1. 需在持有 TDX 憑證且可連網的環境單次呼叫 Wave Watch，保留 `Content-Encoding`、Content-Type、狀態碼與原始 body 大小，確認端點實際是否回 gzip；不得將 ZIP/KMZ 內部壓縮當 HTTP gzip 證據。
2. 需取得 Wave Watch 專屬 schema 或在正式 endpoint 上安全測試 `$select`，才可確認支援與否。
3. 需檢視 Render Build／Runtime Logs 才能定位 502。
4. 本工作階段無法連線到 Solara；六頁與模式切換已由使用者本機驗收回報正常，但沒有本工作階段自行取得的畫面證據。
5. 歷史 DuckDB 是本機 ignored 檔案；V5.5.0 的 Docker builder 會依 CSV 建立部署 DB，但本次沒有 Docker CLI，未重跑 image build。

\n