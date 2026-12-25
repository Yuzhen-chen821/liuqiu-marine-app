# 即時海象 API 可行性初查

查核日期：2026-12-24。此輪只查官方文件與環境金鑰是否存在；未設定憑證，因此實際 API HTTP 請求全部跳過，沒有偽造狀態碼、資料筆數或觀測值。沒有原始回應檔，`data/raw/marine/` 目前為空。

## 官方文件查核

| 資料 | 官方端點／認證 | 可取得資料與篩選 | 頻率／限制 |
|---|---|---|---|
| TDX 長浪監測 Wave_Watch | TDX CWA 服務頁列出「長浪監測 1.0.0」。TDX 使用 OAuth 2.0 client credentials：POST `https://tdx.transportdata.tw/auth/realms/TDXConnect/protocol/openid-connect/token`，之後 Bearer token 呼叫服務。TDX Wave_Watch 具體資源 URI 需登入／Swagger 服務詳情才能核實，本報告不猜 endpoint。 | 欄位、46714D 或行政區篩選、單筆格式目前未能從公開頁確認；待有 TDX 憑證及 API 服務說明後實測。 | TDX 服務頁列免費免審核服務；額度因帳戶級別／服務規則而異，Wave_Watch 個別更新率未由摘要頁揭露。 |
| CWA O-B0075-001 | `https://opendata.cwa.gov.tw/api/v1/rest/datastore/O-B0075-001`；需 CWA 授權碼，可使用 `format=JSON`。 | 官方資料名稱為 48 小時浮標站與潮位站海況監測。預期以測站參數取得站點觀測；實際參數名與回傳欄位需用 Swagger / 說明文件及有憑證的實測確認。此 API 對小琉球浮標是優先候選。 | 平台依資料性質提供更新；未在本輪取得資料集頁詳細更新週期。一般平台建議非地震資料請求相隔 10 秒至 1 分鐘以上；非會員 24 小時 1,000 次，一般會員 2 萬次/日且 2GB，進階會員 30 萬次/日且 20GB。 |
| CWA O-B0076-001 | 同一 datastore API，需 CWA 授權碼。官方資料項目為浮標站與潮位站測站資料。 | 供測站代碼、站名與位置等靜態資料；應以 46714D 或站名定位。其不是逐時海象觀測值來源。欄位細節待有憑證查詢官方回應核實。 | 非即時測站基本資訊；本次沒有實際更新頻率資料回應。 |
| CWA F-A0021-001 | `https://opendata.cwa.gov.tw/api/v1/rest/datastore/F-A0021-001`；需 CWA 授權碼。 | 全臺未來一個月潮汐預報，欄位文件列 `LocationId`, `LocationName`, `Latitude`, `Longitude`, `Date`, `DateTime`, `Tide`, `AboveTWVD`, `AboveLocalMSL`, `AboveChartDatum` 等。可按地點代碼／名稱篩選，琉球鄉實際 LocationId 尚待回應核對。無浪高、週期、浪向、風速或風向欄位。 | 官方資料頁標示每日更新。潮高為不同基準面的公分值；不能將它當作實測水位或沿岸安全判斷。 |

官方參考：[CWA O-B0075-001](https://opendata.cwa.gov.tw/dataset/observation/O-B0075-001)、[CWA O-B0076-001](https://opendata.cwa.gov.tw/dataset/observation/O-B0076-001)、[CWA F-A0021-001](https://opendata.cwa.gov.tw/dataset/forecast/F-A0021-001)、[CWA API 使用說明](https://opendata.cwa.gov.tw/devManual/description)、[TDX CWA 服務頁](https://tdx.transportdata.tw/data-service/cwa)、[CWA API Swagger](https://opendata.cwa.gov.tw/dist/opendata-swagger.html)。

## 本機測試條件與結果

唯讀檢查環境變數是否存在（沒有讀出或輸出值）：

```text
TDX_CLIENT_ID_Set     : False
TDX_CLIENT_SECRET_Set : False
CWA_API_KEY_Set       : False
```

故本輪 HTTP 請求數為 0；HTTP 狀態碼、回應結構、筆數、位元組大小、觀測時間、資料更新時間、實際 46714D 命中結果及欄位單位／缺值均為「未測」。不把文件欄位清單當成此次 API 回應證據。Wave_Watch 的具體 URL 也未確認，因此測試腳本要求使用者另設定 `TDX_WAVE_WATCH_URL`，避免猜端點。

已新增 `tests/test_marine_api.py`，採單次請求模式，不含輪詢；只有找到環境憑證才請求並把原始 JSON 存入 `data/raw/marine/`。目前腳本可先執行以確認跳過條件：

```powershell
$env:CWA_API_KEY = "你的氣象署授權碼"
$env:TDX_CLIENT_ID = "你的 TDX Client ID"
$env:TDX_CLIENT_SECRET = "你的 TDX Client Secret"
$env:TDX_WAVE_WATCH_URL = "登入 TDX Swagger 後確認的長浪監測資源 URL"
& 'C:\大四上\地理資訊系統運用程式\gisprog-app-HW04\.venv\Scripts\python.exe' tests\test_marine_api.py
```

請勿把實際值貼入聊天、寫入程式或報告；建議只在個人 PowerShell 工作階段設定。未設定時直接執行會顯示 SKIPPED，不會發出請求。TDX 用 token 交換後只在記憶體中使用，程式不輸出 token。

## 待辦與研究限制

1. 尚未設定 TDX/CWA 憑證，無法作小規模實際 API 測試。
2. TDX Wave_Watch 的正式 endpoint、欄位、篩選語法與頻率需登入 Swagger 確認；目前沒有臆測 URI。
3. CWA O-B0075/O-B0076 的 StationId 篩選參數及觀測欄位單位／缺值標記需在有授權的原始 JSON 中核對。
4. F-A0021 琉球 LocationId 需由實際回應或官方位置清單確認，不以座標附近地點代替。
5. 後續收到授權並完成單次測試後，才補 HTTP 結果、欄位實值、單位、缺值、回應大小與 raw 檔；不啟動背景輪詢。
