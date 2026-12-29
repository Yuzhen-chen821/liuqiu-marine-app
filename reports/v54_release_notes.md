# V5.4 本機版本說明

## 內容

- 依政府資料開放平臺資料集 122138 的 OGL 第 1 版，核對 46714D 歷史列的來源為 CWA O-B0075-002。
- 以來源 DuckDB 唯讀匯出 721 筆到精簡 CSV，提供來源 manifest、來源顯名及 SHA-256。
- 沿用 V5.3 的 Docker builder 與 V5.1 CSV→DuckDB 初始化程式；history-only manifest 可獨立建立部署 DB，其他快照仍各自受授權檢查。
- Git 與 Docker 白名單只放行歷史 CSV 及兩份 manifest；原始 ZIP、來源 DuckDB、WAL、環境檔、虛擬環境及未確認授權的海象／潮汐／TDX 快照不放行。

## 驗證

- 106 項單元測試通過。
- `compileall`、`import app`、`pip check` 通過。
- 離線 builder 產生 1,060,864 bytes DuckDB，721 筆唯一觀測、717 筆有效波向。
- 觀測期間：2026-11-27 23:00 至 2026-12-27 23:00（UTC+08）。
- 新舊 DB 的 V4.2 全期間分析逐值相等，50／100／200 m 每尺度均有六個景點及每景點 717 個有效角度。
- 歷史建置沒有呼叫 CWA、TDX 或 Token API。

## 尚未驗證

本機沒有 Docker CLI；image build、container 啟動、Render build/start、雲端頁面及重新部署均未測。此次只停在本機驗收，不建立 commit/tag、不 push、不重新部署。
