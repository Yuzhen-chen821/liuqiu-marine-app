# V5.3 雲端資料整合準備紀錄

狀態：V5.3.0 本機正式版本；本次建立本機 commit 與 tag，不 push、不重新部署。

## 本次變更

- 建立授權確認後才可使用的統一部署 manifest、逐檔 SHA-256 驗證及三份快照解析流程。
- 將 V5.1 的 CSV→DuckDB 初始化接到 Docker builder；固定核對 721 筆、717 筆有效波向及既有觀測期間。
- Docker build 無任何資料輸入時略過初始化；有輸入但來源／授權／雜湊／格式不符時停止。
- Snapshot loader 優先讀經驗證後的部署檔，開發環境仍可讀本機原始快照；Snapshot 不會回退 Live。
- 歷史資料庫缺失時改顯示一般提示，錯誤文字不含伺服器絕對路徑。

## 授權與資料界線

CWA O-B0075-001／002 產品頁列出「氣象資料開放平臺使用規範」；CWA 潮汐 F-A0021-001 的產品級散布條件、TDX Wave_Watch 個別產品與來源單位的快照再散布規範、以及 721 筆歷史匯出是否允許公開部署仍待書面確認。當前沒有真實部署 manifest，三份快照與歷史 CSV 均未進入部署目錄或 Docker image。完整盤點見 `reports/v53_cloud_data_integration.md`。

## 驗證狀態

合成資料測試通過授權 gate、離線建立、SHA-256 tamper rejection、無輸入略過及零 API 呼叫。完整 105 項單元測試（3.137 秒）、`compileall`、`import app`、`pip check`、`git diff --check` 通過。無核准資料時 optional builder 確認略過、沒有建立空 DB；因此程式路徑不會因歷史資料缺少而中止。測試與合成 fixture 不在 Docker allowlist，Runtime stage 僅複製 App、services 與 processed 資料。Docker CLI 不可用，Docker image build／container start、Render 與瀏覽器均未實際驗證；詳見 `reports/v53_cloud_data_integration.md`。
