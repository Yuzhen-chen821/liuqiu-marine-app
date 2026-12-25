# V2.2 潮汐與長浪 API 查核／測試準備

查核基準：V2.1.0，commit `56f33938be7ff7d04e5be86a5de45c279718c965`。本輪只查核來源、既有檔案與測試條件，沒有修改 `app.py`、既有服務模組或 V1/V2.1 地圖功能；沒有呼叫即時 API。

## 1. 中央氣象署 F-A0021-001

### 本機保存 JSON 的實際內容

檔案：`data/raw/marine/cwa_tide_forecast.json`，620 bytes。JSON 可解析，根層實際為小寫 `success`、`result`、`records`：

- `success` 為字串 `"true"`。
- `result.resource_id` 為 `F-A0021-001`。
- `result.fields` 有 `LocationName`、`LocationId`、`Latitude`、`Longitude`、`DateTime`、`AboveTWVD`、`AboveLocalMSL`、`AboveChartDatum` 等欄位。
- `records.dataid` 為 `F-A0021-001`，`records.TideForecasts` 是空陣列。

所以這份檔案 HTTP/API envelope 看起來成功，但沒有任何潮汐地點或事件；不是已有琉球事件被篩選掉。缺少保存的實際 request URL/query parameters、HTTP headers 與下載時間，無法單憑此 JSON 判定為何 API 當時回空資料。可能因素包括當時資料供應狀態或實際查詢條件；目前沒有證據可選定其中一項。此檔不提供下一次滿潮／乾潮，也不能用來製作 24–48 小時事件清單。

### 官方地點資料

中央氣象署 F-A0021-001 產品地點表列出：

| LocationName | LocationId | 經度 | 緯度 | 意義／限制 |
|---|---:|---:|---:|---|
| 屏東縣琉球鄉 | `10013220` | `120.3833` | `22.3533` | 官方鄉鎮潮汐預報代表地點，不是 46714D 浮標座標，也不應描述成浮標預報 |

地點代碼與座標依官方產品說明 PDF 的 location table。產品說明指出，潮汐由調和分析產生；未設潮位站的位置會以數值模式與鄰近潮位站預報關係調整。資料是滿／乾潮事件，不是官方逐時潮高序列。

### API 查詢方式與後續驗證

- 官方資料編號：`F-A0021-001`；官方 REST 路徑型態：`https://opendata.cwa.gov.tw/api/v1/rest/datastore/F-A0021-001`。
- 會員授權值只從 `CWA_API_KEY` 讀取，採官方 API 文件所列 Authorization 認證方式；輸出／報告不記錄金鑰。
- 使用 `format=JSON`。官方資料欄位包含 `LocationId`，但目前尚未從 Swagger 的此 endpoint schema 取得 `LocationId` 是可用 server-side query parameter 的證據，因此建議先單次抓取後依 JSON 欄位本機篩選 `LocationId == "10013220"`；不以未確認的參數猜測地點篩選。
- 本次 Codex 程序環境中 `CWA_API_KEY` 未設定，故未發送即時請求。待金鑰存在的 PowerShell 工作階段單次測試時，需記錄 HTTP status、Content-Type、bytes、success 型別、TideForecasts 筆數與琉球地點筆數；不得列印 URL query 或授權值。
- 官方資料集更新頻率為每日。若後續資料整合，初始 TTL 建議 24 小時，並在每日發布窗口之後重試一次；失敗時保留最後成功回應和擷取時間，狀態標示過期。

### 潮高基準

官方欄位說明定義三欄單位均為公分（cm），基準不同：

| 欄位 | 官方定義 | 本輪建議 |
|---|---|---|
| `AboveTWVD` | 相對臺灣高程系統；官方註記本島引測至臺灣高程基準、離島引測至當地離島高程，部分潮位站未引測 | 不建議在 UI 簡寫成所有位置都相對同一固定基準面 |
| `AboveLocalMSL` | 相對當地平均海平面 | 適合表示相對當地平均海平面的潮位預報；UI 標籤需寫清楚基準 |
| `AboveChartDatum` | 相對海圖基準 | 航海圖使用基準，與前兩者不同 |

**建議 V2.2 先採 `AboveLocalMSL`，標籤寫「潮高（相對當地平均海平面，cm）」**。三欄不得相加、平均或交替顯示。仍需在有授權的即時回應確認這三欄對 `10013220` 都有值；若選定欄位缺值就顯示「暫無資料」。

### 事件篩選

有真實回應後，將帶時區的 `DateTime` 解析為 Asia/Taipei 時間，取 `DateTime > now` 中最早的 `Tide == 滿潮` 與最早的 `Tide == 乾潮`。24–48 小時事件範圍採 `[now, now+48h]`，可同時在圖表標示 24h／48h 視窗。這是待實作規則；目前無琉球即時事件可列。

## 2. TDX CWA Wave Watch

### 課程檔案搜尋

已搜尋 `115-1_GISprog` 的 Notebook、Python 與 Markdown 原始碼，以及 HW04 的 TDX notebook；未找到 Wave Watch／Wave_Watch 的歷史端點字串或曾成功取得 20 筆長浪圖徵的測試輸出。因此本報告不猜測 TDX Wave Watch URL。課程 Notebook `notebooks/10_TDX即時資料.ipynb` 有一般 TDX OAuth 流程，並記載 token 回應的 `expires_in`；它示範的是 YouBike，不能拿來推斷 Wave Watch endpoint 或回應欄位。

本執行程序中 `TDX_CLIENT_ID`、`TDX_CLIENT_SECRET`、`TDX_WAVE_WATCH_URL` 皆未設定，沒有嘗試 token 或 API 呼叫。請在本機 PowerShell 確認三個環境變數存在（不要貼出值），其中 `TDX_WAVE_WATCH_URL` 須由你曾成功使用的測試紀錄、TDX 登入後服務頁／Swagger，或可靠的本機紀錄取得；確認後再做單次請求。

### 可確認與未確認範圍

- TDX 官方 CWA 服務頁列有「長浪監測 1.0.0」，但目錄頁本身不足以確認資源 URI、方法、參數、欄位、更新頻率與 TTL。
- 課程 Notebook 的通用 OAuth 範例使用 TDX token endpoint `https://tdx.transportdata.tw/auth/realms/TDXConnect/protocol/openid-connect/token`，以 client credentials 換取 `access_token`，依回應 `expires_in` 管理 token；API 基底為 `https://tdx.transportdata.tw/api/basic`。Wave Watch 是否沿用該 API base／該 URI，仍須以實際官方服務文件確認。
- OAuth token 快取應在 `expires_in` 到期前保留安全緩衝更新；不記錄 token、client ID 或 secret。Wave Watch 資料快取 TTL 必須待官方更新頻率查明後再定，不能套用 CWA 潮汐 24 小時 TTL。
- 測試預計檢查 HTTP status、Content-Type、JSON／GeoJSON 根型別、Feature 數、幾何型別與座標、更新／觀測時間、各屬性欄位及缺值。小琉球篩選需先按實際欄位定義和地理圖徵核對 46714D 或島上周邊位置；不能把「靠近小琉球」直接當成測站代碼等同。
- 長浪狀態只按官方欄位原值和官方定義展示。未找到官方警報分類與門檻前，不把數值換算成警報或安全等級。

## 3. 本輪 API 測試狀態

| 資料源 | 本機靜態檢查 | 本輪即時請求 | 結果 |
|---|---|---|---|
| CWA F-A0021-001 | 620-byte JSON，`success="true"`，`TideForecasts=[]` | 未測；無 `CWA_API_KEY` | 找到官方琉球鄉 LocationId／座標，未取得事件時刻與潮高 |
| TDX Wave Watch | 課程一般 OAuth 範例存在，Wave Watch URL／回應紀錄未找到 | 未測；TDX 三個環境變數皆未設定 | 必須先找回官方 Wave Watch URL；不猜 URL |

## 4. 建議下一步

1. 由使用者本機既有成功紀錄提供 Wave Watch URL（僅 URL，勿含 query token／憑證）；或在登入後 TDX 服務頁確認後，以 `TDX_WAVE_WATCH_URL` 設定。
2. 在同一個已設定金鑰的 PowerShell 工作階段各跑一次潮汐及 Wave Watch 單次測試，保存不含認證資訊的原始回應與輸出。
3. 確認琉球潮汐實際事件、單位和基準，以及 Wave Watch 的官方欄位、位置、狀態和更新時間後，再建立獨立服務與單元測試。
4. 資料層驗證成功後，才討論是否修改 `app.py`。手機版及真實多使用者測試仍須分開驗收。

## V2.2.1 琉球鄉潮汐服務實作與驗證

### 使用者提供的即時 API 驗收紀錄

使用者先前以 `LocationId=10013220` 單次呼叫 F-A0021-001，提供的終端結果為 HTTP 200、`application/json`、API success true、Content-Length 18,096、`TIDE_FORECAST_COUNT=1`、`LIUQIU_FOUND=True`。Codex 本次沒有 `CWA_API_KEY`，沒有重新呼叫線上 API。原始 JSON 保留在本機 `data/raw/marine/20261225_142735/F-A0021-001.json`（磁碟大小 18,992 bytes）；`.gitignore` 排除 `data/raw/marine/**/*.json`。

### 實際保存 JSON 分析

使用專題 Python 3.12.10 讀取保存檔：`success="true"`、`result.resource_id=F-A0021-001`、`records.TideForecasts` 1 筆；其中 `Location` 是 object，`LocationId=10013220`、經度 120.38330、緯度 22.35330、`TimePeriods.Daily` 32 天。合併每日 `Time[]` 後共有 114 筆事件：57 滿潮、57 乾潮。預報時間範圍 `2026-12-25T03:22:00+08:00` 至 `2027-01-25T21:54:00+08:00`。以上是保存檔內容，不是本次重新取回的即時資料。

保存檔字串欄位可見 UTF-8 被錯誤 Latin-1 解碼的 mojibake（例如地名與 Tide 標籤）。`services/tide_api.py` 對此種字串嘗試 Latin-1 bytes 再 UTF-8 解碼；經緯度、ID 與事件潮高均照原資料解析，不改動保存檔。`AboveLocalMSL` 114 筆目前均非缺值；保存資料包含負值，服務保留負潮高。缺值會保持 `None`。

以本次分析機器時間 `2026-12-25T14:30:03+08:00` 篩選保存檔，下一次滿潮為 `2026-12-25 20:19 +08:00`，AboveLocalMSL `76 cm`；下一次乾潮為 `2026-12-26 04:10 +08:00`，AboveLocalMSL `-68 cm`。未來 48 小時共有 8 筆事件。這些時間和值屬於該保存預報檔在該分析時間的內容；頁面執行時會依當下 Asia/Taipei 時間重新篩選快取事件。

### 服務及 UI

- 新增 `services/tide_api.py`，讀取 `CWA_API_KEY`，使用官方已驗證的 `LocationId=10013220` 查詢參數與 JSON 格式；服務不讀人工快照作為正式資料來源。
- 潮汐服務有獨立程序共用快取，TTL 86,400 秒，鎖涵蓋請求；手動更新可強制呼叫。每日更新的精確發布時刻未在使用者回應中保存，故不假定固定發布時刻；跨午夜事件篩選在每次頁面 render 以 Asia/Taipei 現在時間重新計算。API 失敗保留最後有效資料並標示過期；失敗後 300 秒內自動重試節流，手動更新仍可強制重試。
- `app.py` 保留 V2.1 海象、地圖及景點功能，另加下一次滿／乾潮卡、事件表、獨立更新按鈕、基準與地點說明，以及未來 48 小時事件點圖。圖上只繪製真實潮汐事件圓點，不連線、不插值，並標示「不代表逐時潮高」。
- CWA 潮汐與 O-B0075 海象快取互相獨立。未能取得潮汐時只顯示潮汐區錯誤，不會阻斷 V2.1 地圖及海象資料。

### 實際程式測試

使用 `.venv\Scripts\python.exe -m unittest tests.test_tide_service -v`，7 項全通過：JSON 結構／字串 success、LocationId、跨午夜下一次滿／乾潮、負潮高與缺值、保存檔 mojibake 修復、TTL／失敗回退、併發單飛，以及重複讀取不增加呼叫。測試使用程式內合成結構夾具，不代表真實潮汐資料。完整終端輸出保存於 `reports/tide_service_tests_v22.txt`。

使用 `.venv\Scripts\python.exe -m py_compile app.py services\tide_api.py services\marine_api.py tests\test_tide_service.py`，實際輸出 `PY_COMPILE_EXIT=0`。`import app` 輸出 `APP_IMPORT=OK`，靜態圖層筆數維持 6／1／2，且匯入 `services.tide_api`。V2.1 `tests.test_marine_service` 回歸測試 6 項通過。

即時 API 在 Codex 工作階段仍未重新測：`CWA_API_KEY` 未繼承。需要使用者在本機已設定金鑰的 PowerShell 執行單次測試確認 TLS、HTTP、Content-Type、API success、琉球 ID 與最新資料；不把保存檔或上列歷史事件稱為目前即時值。

### 使用者本機瀏覽器驗收（V2.2.1）

使用者回報目前本機瀏覽器已能顯示 V2.1 海象監測與 V2.2.1 潮汐預報核心內容。這項紀錄僅表示主要畫面與內容可顯示；潮汐／海象獨立手動更新、手機版版面及真實多使用者隔離仍未驗證，不標示通過。Codex 本次未取得 API Key，也未把本機畫面回報成 Codex 直接目視證據。
