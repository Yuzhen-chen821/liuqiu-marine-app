# V5.2.0 期末專題規格符合性檢查：Live／Snapshot 展示

檢查日期：2026-12-29（本機工作階段）
專案版本基礎：V4.3.2；本次建立 V5.2.0 本機版本。沒有 push 或重新部署。

## 摘要

原本 App 沒有使用者可切換的資料模式，且 `Page` 初次建立就呼叫 CWA 海象、CWA 潮汐及 TDX Wave Watch 服務。這會讓進入首頁時即碰到 API；TDX 服務在需要新 Token 時也會呼叫 Token endpoint。

本次新增全站 `Snapshot`／`Live` 控制，`MARINE_DATA_MODE` 可設定啟動模式；未設定或無效值均保守使用 Snapshot。Snapshot 只讀本機原有的真實快照，透過離線解析器供六個頁面使用，不呼叫 CWA API、TDX Wave Watch API 或 TDX Token API。Live 僅在進入需要資料的頁面時委派到原有 TTL 共用服務。原始快照再散布授權尚未確認，因此未複製快照、未放寬 Git／Docker 忽略規則；目前 Render image 不會有這些快照。若部署端缺檔，Snapshot 顯示缺資料，不會自動改成 Live。

## 模式檢查

| 項目 | 實際結果 | 分類 |
|---|---|---|
| 手動切換 Live／Snapshot | `app.py` 加入全站控制；本機預設 Snapshot；`MARINE_DATA_MODE=live` 可預設 Live | 程式與單元測試通過；瀏覽器按鈕未實測 |
| Snapshot 是否呼叫 CWA 海象 API | `services/data_mode.py` 只讀檔案並呼叫 `parse_response` | 單元測試證明不進 Live service |
| Snapshot 是否呼叫 CWA 潮汐 API | 只讀本機 JSON 並離線解析 | 單元測試證明不進 Live service |
| Snapshot 是否呼叫 TDX Wave Watch API | 只讀本機 ZIP 並呼叫離線 `parse_archive` | 單元測試證明不進 Live service |
| Snapshot 是否取得 TDX Token | Snapshot routing 不呼叫 `get_wave_watch_data` 或 `get_access_token` | 單元測試以 mock 驗證兩者均未呼叫 |
| Live 是否保留原 TTL | 路由委派原服務；海象 900 秒、潮汐 86400 秒、TDX 3600 秒；TDX token 按 `expires_in` 緩衝管理 | 程式路徑檢查；既有服務測試仍適用 |
| 切換頁面或景點 | Live 導覽只路由目前頁面需要的資料；Snapshot 不進 Live 路由；景點選取不呼叫資料路由 | 分派單元測試與程式檢查；瀏覽器網路面板未測 |
| 兩位使用者／多人 | UI mode state 為 Solara component state；API TTL 是同一 Python process 的 module cache | 狀態設計可檢視；真實多人瀏覽器未測，跨 instance 不共用 cache |

Snapshot 個別更新按鈕只重新讀本機快照；Live 更新按鈕才強制呼叫對應的單一資料服務。Live 模式下，頁面導覽會依目前頁面載入需要的服務，例如歷史頁不呼叫即時 API；各 getter 可由 TTL 快取略過請求。景點變更不呼叫 API。切回 Snapshot 只重新讀本機快照，不呼叫 API。

## 可用快照盤點

以下均是現有本機檔案，未複製、未修改、未加入 Git，也沒有納入 Docker build context。資料授權尚未確認可公開再散布；此表只證明本工作目錄存在並可離線解析，不代表授權核可。

| 內容 | 本機來源 | 實際離線解析結果 | 顯示時間／來源 |
|---|---|---|---|
| 即時海象快照 | `data/raw/marine/20261224_235701/O-B0075-001.json` | 測站 46714D 可解析；最新紀錄 `2026-12-24T23:00:00+08:00` | 中央氣象署 O-B0075-001；明確提醒非即時 |
| 琉球鄉潮汐快照 | `data/raw/marine/20261225_142735/F-A0021-001.json` | `LocationId=10013220`；114 筆滿乾潮事件；涵蓋 `2026-12-25T03:22:00+08:00` 至 `2027-01-25T21:54:00+08:00` | 中央氣象署 F-A0021-001；明確標示預報區間及非即時 |
| 長浪快照 | `data/raw/marine/tdx_wave_watch_20261225T090734594812Z.zip` | 28,516 bytes；20 個有效 Point；小琉球監測點可匹配 | TDX Wave Watch；KML 原文更新時間為 12 月 25 日 16 時，無年份／時區時不補推定 |
| 空間分析 | 已驗證 `data/processed/` 靜態 GeoJSON／衍生結果 | 不需要 API；即時波向在 Snapshot 取自上述浮標快照 | 1／2／3 km 是研究尺度，不代表官方安全範圍 |
| 歷史分析 | 本機 `data/processed/marine_history/marine_history.duckdb` | 本機檔存在；唯讀基線 721 筆，717 筆非空波向，日期至 2026-12-27 23:00 +08 | 真實 DB 未授權公開再散布；Docker／Git 排除，Render 歷史頁仍會提示缺資料 |

潮汐快照 parser 依既有已確認的 `LocationId=10013220` 映射顯示「屏東縣琉球鄉」，不依賴快照內編碼錯亂的 LocationName 字串。TDX KML 原始狀態文字保留來源值，沒有推導安全等級。所有日期均來自原始資料欄位；本機檔案修改時間只作檔案來源追溯，不被標成 API 擷取時間。

## 快取與 API 呼叫量估算

快取行為：

- CWA O-B0075-001 海象：900 秒，程序共用。
- CWA F-A0021-001 潮汐：86400 秒，程序共用。
- TDX Wave Watch：3600 秒資料 TTL（專案設計值，服務頁未公布 Wave Watch 個別更新頻率）；Token 依 API 回傳 `expires_in`，保留更新緩衝並以鎖共用。
- Snapshot：不經過 Live getter，因此不會消耗上述 CWA／TDX API 請求或 Token 請求。
- 不同頁面切換不強制更新；只有明確切入 Live 或使用 Live 資料服務更新按鈕才會走 Live 路由。

以單一常駐 Python process、Live 持續有人使用且每個 TTL 到期後都再觸發資料為假設：

| API | TTL／token | 估算次數／日 | 估算次數／30 日 |
|---|---:|---:|---:|
| CWA 海象 O-B0075-001 | 900 秒 | 96 | 2880 |
| CWA 潮汐 F-A0021-001 | 86400 秒 | 1 | 30 |
| TDX Wave Watch 資料 | 3600 秒 | 24 | 720 |
| TDX OAuth token | 約每日檢查／到期緩衝 | 約 1 | 約 30 |
| 合計 HTTP request（含 token） | 僅持續有觸發時 | 約 122 | 約 3660 |

此為 TTL 到期後仍有人觸發的上限估算，不是固定輪詢。無人切 Live 時呼叫為 0；單次展示通常在 Live 切換最多觸發 2 次 CWA 資料、1 次 TDX 資料及可能 1 次 Token，之後多數切換會命中 cache。跨 process／instance 各有獨立快取。使用者手動強制更新可額外增加請求，因此不能把上表當成硬上限。

### TDX gzip、`$select` 及點數

已知 Wave Watch 單次回應為 `application/octet-stream`，`Content-Disposition` 是 ZIP 檔名，ZIP member 是 KMZ。ZIP/KMZ 內部壓縮與 HTTP `Content-Encoding: gzip` 是不同層次。已保存的本機測試摘要未列出可確認的 HTTP `Content-Encoding` 值，故 HTTP gzip 支援標為**未確認**；本次不新增 `Accept-Encoding` 或假設伺服器會 gzip。

TDX 平臺通用說明提及 OData `$select`、`$filter`、`$top` 可縮小標準資料服務回傳內容；但 Wave Watch 是已實測回傳 ZIP/KMZ 的產品資源，公開服務頁沒有其 OData schema 或參數定義。故不能確認 `$select` 適用 Wave Watch，也沒有加入該參數。TDX CWA 服務頁標示免審核提供資料，但該頁目前顯示的計次／點數欄不是可用額度或費率的充分證據；TDX 通用 Swagger 上的換算也未確認適用 Wave Watch。報告只估 HTTP 呼叫次數，不估 TDX 點數或費用。

CWA 官方開發指南說明 API 以授權碼讀取資料，FAQ 指示帳戶可查下載次數與流量使用統計；本次查到的官方頁未給出本專案各 API Key 固定每日額度。因此 CWA 次數提供需求估算，不聲稱額度不會超限。

來源：

- [TDX CWA 服務目錄](https://tdx.transportdata.tw/data-service/cwa)
- [TDX 服務使用流程](https://tdx.transportdata.tw/about/service)
- [TDX 平臺資料與授權說明](https://tdx.transportdata.tw/about/tdx)
- [TDX 訂閱／計費說明](https://tdx.transportdata.tw/pricing)
- [中央氣象署 API 開發指南](https://opendata.cwa.gov.tw/devManual/insrtuction)
- [中央氣象署 API FAQ](https://opendata.cwa.gov.tw/faq)

## 驗證結果

| 檢查 | 實際結果 | 分類 |
|---|---|---|
| Snapshot 三來源離線載入 | CWA 46714D、114 琉球潮汐事件、TDX 20 Point 均解析成功 | 通過（本機真實既有檔案） |
| Snapshot 無 API／Token 路由 | 新單元測試 mock 住三個 Live getter 及 Token 路由；Snapshot 未呼叫 | 通過（單元測試） |
| Live 保留共用服務 | 新測試確認 Live 分派至原服務，`force_refresh` 參數保留；頁面測試確認僅路由所需資料集（歷史頁為空） | 通過（分派單元測試；網路請求未測） |
| 快照缺失時行為 | 測試證明回傳明確 unavailable 狀態，不回退 Live | 通過（單元測試） |
| 完整測試 | `.venv` `python -m unittest discover -s tests -v`：`Ran 100 tests in 4.182s — OK` | 通過 |
| Python 編譯 | `.venv` `python -m compileall -q app.py services tests scripts`，結束碼 0 | 通過 |
| App 匯入 | `.venv` `import app` 輸出 `APP_IMPORT=OK` | 通過 |
| 套件檢查 | `.venv` `python -m pip check` 輸出 `No broken requirements found.` | 通過 |
| Git patch 格式 | `git diff --check` 結束碼 0；Git 僅提示 LF／CRLF 工作目錄轉換 | 通過 |
| 本機快照／API 計數 | 三組 Snapshot availability 均 True；Tide 114 events、TDX 20 features；marine、tide、wave 之 API/token attempt 計數均 0 | 通過（本機離線執行） |
| 本機歷史資料 | 唯讀 coverage：721 列，2026-11-27 至 2026-12-27；資料庫未複製／未納入 Docker | 通過（僅本機） |
| 本機 server | 專題 `.venv` 設定 `MARINE_DATA_MODE=snapshot` 啟動，`http://127.0.0.1:8795` HTTP 200；測試 server 已停止 | 通過（HTTP 回應，不代表 UI） |
| 瀏覽器桌面／手機模式按鈕與六頁 | Chrome automation 無法取得 accessibility state，已停止重試；桌面與手機按鈕、頁面切換均未操作 | 未測 |
| Live 網路面板、真實多人 | 本次未操作瀏覽器，也未發起 Live API | 未測 |
| Render Snapshot 實際可讀 | raw files 與 DuckDB 由 Docker context 排除，部署端沒有核准快照 | 條件式未通過：需先釐清授權及合法供應方式 |

## 未確認事項

1. CWA 及 TDX 快照可否再散布到公開 Repository／Docker image；未確認前不得加入 deploy data allowlist。
2. TDX Wave Watch HTTP gzip 回應及 `$select` 參數支援。
3. Wave Watch 專屬 TDX 點數單價／方案額度，以及 CWA API Key 的固定日額度。
4. 多 Render instance 間 TTL 與 Token cache 不共用；本次未改成外部共用 cache。
5. 瀏覽器 UI 仍待使用者本機操作驗收；本次測試不等於視覺及互動驗收。

本次未修改任何原始快照、GeoJSON、歷史 DuckDB、API TTL／Token 實作或其他頁面分析邏輯；不 push、不重新部署。報告不代表 Render 已更新或瀏覽器驗收完成。
