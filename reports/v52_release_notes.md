# V5.2.0 本機正式版本紀錄

日期：2026-12-29
版本：V5.2.0（本機 commit；不 push、不重新部署）

## 版本內容

- 新增 `MARINE_DATA_MODE` 環境變數。接受 `snapshot`、`live`（不分大小寫）；未設定或值無效時以 Snapshot 啟動。Render 要用 Live 時可在 Dashboard 設 `MARINE_DATA_MODE=live`。
- 保留介面手動模式切換。Snapshot 只讀本機真實快照，缺資料時明確提示，絕不回退至 CWA／TDX API 或 Token API。
- Live 依目前頁面載入所需資料，仍走既有 CWA 海象 900 秒、潮汐 86400 秒及 TDX Wave Watch 3600 秒共用 TTL；Token 仍依回傳期限快取。歷史頁與景點選取不觸發即時 API。
- 顯示模式、非即時警語、原始觀測／預報／監測時間及資料來源。
- 保留六個功能頁、GIS 分析及歷史 DB 讀取程式。沒有變更 API 服務端點、TTL 或既有分析算法。

## 資料與授權

本機可離線解析：46714D 海象快照、`LocationId=10013220` 的 114 筆潮汐事件、20 個 TDX Wave Watch 圖徵，以及本機 DuckDB 的 721 筆歷史列。上述真實快照及 DB 再散布授權仍未確認，沒有加入 Git 或 Docker image；Render 未取得經授權的快照時，Snapshot 會如實顯示缺資料。

## 實際驗證

- 本機 Solara process 使用 `MARINE_DATA_MODE=snapshot` 啟動，`http://127.0.0.1:8795` 回應 HTTP 200。啟動預設為離線模式，不需要發出 API 請求。
- 已知真實快照離線解析成功；三組 API／Token attempt counter 為 0。
- 新增 data mode 單元測試，涵蓋預設與環境變數解析、Snapshot 不觸發三組 API／Token、缺檔保底、頁面資料分派、Live 對既有 cache getter 的委派。
- 完整測試：`Ran 100 tests in 4.182s — OK`。`compileall -q app.py services tests scripts` 通過，`import app` 輸出 `APP_IMPORT=OK`，`pip check` 輸出 `No broken requirements found.`，`git diff --check` 通過（Git 只提示 LF／CRLF 工作目錄轉換）。
- **桌面及手機瀏覽器模式按鈕未能實測**：本機 Snapshot server 有 HTTP 200，但 Windows browser helper 無法擷取 Chrome accessibility state；未把 HTTP 200 或單元測試當成 UI 通過。Server 已停止。
- Render build、Render service env、公開快照及公開頁面模式切換未測；本次沒有部署。

## 提交範圍

預計版本提交僅含 App／mode service／單元測試／README／版本報告及無真實資料的離線 DuckDB initializer 程式。排除 API 憑證、`.env`、`.venv`、`data/raw/` 快照、`data/processed/marine_history/*.duckdb`、WAL 及 Solara／測試輸出。實際 staged 清單及敏感檢查於 commit 前核對；本機 commit hash 與 tag 在完成後回報。
