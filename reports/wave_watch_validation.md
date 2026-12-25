# V2.2.3 長浪監測資料查核與單次測試紀錄

查核日期：2026-12-25（臺灣時間）
專案版本基礎：V2.2.2，commit `2251045281289ac7d841136462841c42ec7a1143`，標籤 `v2.2.2`。

## 使用者提供的本機單次回應結果

使用者已核實並提供下列 URL：

`https://tdx.transportdata.tw/api/cwa/api/v1/MED/product/raster/analysis/Wave_Watch`

使用者提供的實際終端輸出摘要：

| 檢查 | 結果 |
|---|---|
| Token 請求次數／HTTP | 1 次／200 |
| Token `expires_in` | 86400 秒 |
| Wave Watch 請求次數／HTTP | 1 次／200 |
| Content-Type | `application/octet-stream` |
| Response bytes | 28,521 |
| JSON 解析 | 舊版程式因 Content-Type 不含 `json` 而輸出 `SKIPPED_INVALID_HTTP_OR_CONTENT_TYPE`；這不是資料不存在或 API 失敗的證據 |

這些是使用者提供的本機測試值，Codex 未持有本次 TDX 憑證，也未取得這次 response body。此次提供的摘要沒有包含 `Content-Disposition`、`Content-Encoding`、原始 bytes 或快照檔案，因此目前無法確認 body 是 UTF-8 JSON/GeoJSON、壓縮 JSON、ZIP 或其他格式；Feature 數、屬性鍵、geometry、46714D 命中與長浪欄位值都尚未得到實際資料證據。沒有將 28,521 bytes 重建成假快照。

### 更新：使用者確認 API 回傳 ZIP/KMZ

使用者後續提供的最新本機輸出為：Token 請求 1 次、HTTP 200、`expires_in=86400` 秒；資料 API 請求 1 次、HTTP 200、Content-Type `application/octet-stream`、Content-Disposition `attachment; filename="Wave_Watch_20261225.zip"`、28,517 bytes；程式辨識 `PAYLOAD_KIND=ZIP_ARCHIVE`，外層 ZIP 有 1 個 member：`2026-12-25-16_waveWatch.kmz`。這確認目前看到的是 ZIP 內含 KMZ 的容器格式，但沒有提供 member bytes 或回應快照，因此 KML Placemark 及測站欄位仍未實際解析。

### 更新：座標解析失敗診斷與離線解析

使用者回報的本機錯誤為 `ValueError: KML coordinates 不是 lon,lat[,alt] 格式`。專題工作目錄目前沒有 28,517-byte ZIP，也沒有 KMZ/KML；因此無法提供真實 Placemark 名稱、元素路徑、原始 coordinates 文字或欄位數。舊版例外只回報通用訊息，不能據此判定是空白、逗號數、空高度、多組座標或 MultiGeometry 所致。已改為逐 Placemark 回報解析診斷；本機拿到 ZIP 後可由離線模式取得具體原因，不會交換經緯度、填值或略過失敗圖徵而不留紀錄。

## 官方資料來源查核

| 項目 | 查核結果 | 來源／限制 |
|---|---|---|
| TDX 服務目錄 | TDX CWA 服務頁列有「長浪監測 1.0.0」，並說明 CWA 資料服務屬免審核提供資料 | [TDX CWA 服務頁](https://tdx.transportdata.tw/data-service/cwa) |
| Wave Watch API URL、方法及回應規格 | URL 依使用者本機成功單次測試提供：`https://tdx.transportdata.tw/api/cwa/api/v1/MED/product/raster/analysis/Wave_Watch`，使用 GET（由本次測試程式呼叫方式）；公開服務目錄未顯示該 URI 的 OpenAPI schema、參數或欄位規格，因此 URL 來源和 HTTP 200 有使用者實測證據，欄位語義仍未核實 | [TDX CWA 服務頁](https://tdx.transportdata.tw/data-service/cwa)；課程目錄內 `10_TDX即時資料.ipynb`、`06_GeoPandas與TDX (作業).ipynb` 未找到歷史 Wave Watch endpoint 或圖徵樣本 |
| OAuth | TDX 官方 SampleCode 說明使用 OIDC Client Credentials：POST token endpoint，form 欄位 `grant_type=client_credentials`, `client_id`, `client_secret`；資料 API 使用 `Authorization: Bearer ...` | [TDX 官方 SampleCode 認證文件](https://github.com/tdxmotc/SampleCode) |
| Token 有效期 | 官方範例 token 回應含 `expires_in` 秒，文件範例預設 86400 秒；程式應以實際回應為準，不硬編碼時效 | 同上 |
| 呼叫額度 | 官方範例載明 token endpoint 每 Client ID 每分鐘最多 20 次，與資料 endpoint 分開計算；資料 API endpoint 限額依會員訂閱方案，不是固定通用數值 | 同上；[TDX 訂閱收費說明](https://tdx.transportdata.tw/pricing) 的公開內容未能確認本帳戶方案或 Wave Watch 專屬額度 |
| TDX 更新頻率 | 服務摘要未揭露「長浪監測 1.0.0」的個別更新頻率；不能據此決定長浪快取 TTL | [TDX CWA 服務頁](https://tdx.transportdata.tw/data-service/cwa) |

TDX 測試程式只接受 `TDX_WAVE_WATCH_URL` 環境變數中的 HTTPS `tdx.transportdata.tw` 網址；若變數缺少，會在 token 請求前停止。這是安全措施，不代表 URL 已經官方核實。

## 官方替代資料集：中央氣象署長浪監測

政府資料開放平臺的「Long-wave monitoring data／長浪監測資料」由中央氣象署提供，列出的欄位是 `StationName`, `StartTime`, `EndTime`, `WarningStatus`, `MaximumWaveHeight`，更新頻率每小時，採政府資料開放授權 1.0，免費。資料集頁目前列欄位名稱與下載資源，但未在欄位表中列出 `StationID`、經緯度或 `WarningStatus` 的代碼值表。

來源：[政府資料開放平臺資料集 98767](https://data.gov.tw/en/datasets/98767)

中央氣象署一般海象資料標準將 Maximum WaveHeight 定義為採樣期間以零上切法求得的最大浪高，單位公尺（m）；但是尚未從該資料集專屬產品說明核對此定義是否完整套用至資料集 98767。故本報告把公尺列為官方一般標準的依據，不假設其資料集專屬欄位品質／處理方式已被驗證。[CWA 海象資料標準](https://opendata.cwa.gov.tw/opendatadoc/insrtuction/CWA_Data_Standard.pdf)

中央氣象署另將「長浪即時訊息」定義為沿岸資料浮標觀測到平均週期大於 8 秒、示性波高大於或等於 1.5 公尺時發布。此為官方警訊定義，不能直接拿來推導本 API 的 `WarningStatus` 代碼、欄位值或特定小琉球警報。[CWA 警特報種類及定義](https://www.cwa.gov.tw/Data/prevent/alert_color.pdf)

### 與 TDX Wave Watch 的差異／限制

兩者都與長浪監測有關，但目前只能確認資料提供者與主題有關聯，不能證明資料內容相同：TDX 目錄標示「長浪監測 1.0.0」，未公開可核對的 schema、更新頻率與警示定義；政府資料集列 5 個欄位且每小時更新，未列站碼與座標。尚未取得 TDX 真實回應前，不會把政府資料集的欄位、單位或更新頻率直接套用到 TDX。政府資料集僅提供站名，也不能單靠欄位清單可靠地確認 `46714D`。

## 單次測試程式

更新 `tests/test_wave_watch_api.py`。程式使用 Python 標準函式庫，不新增套件；TLS/SSL 憑證驗證維持預設開啟。即使 Content-Type 是 `application/octet-stream` 也會檢查 bytes：記錄 Content-Disposition、Content-Encoding、前 16 bytes 的 hex；依 HTTP Content-Encoding 解壓 gzip/deflate；辨識 ZIP、gzip、UTF-8/UTF-8 BOM、HTML、XML/text、JSON 與一般二進位格式。外層 ZIP 只在記憶體讀取 `.kmz` 或 `.kml` member，KMZ 只讀內部 `.kml`；不呼叫 `extractall`，不跟隨 NetworkLink，不載入其他附件。限制外層/單一 member/累計解壓大小、member 數、壓縮比及 ZIP 巢狀層數。XML 解析前拒絕 DTD/ENTITY，使用 ElementTree 解析，不做外部實體解析或執行 KML description。

KML 解析 Placemark、Name、Description、ExtendedData、TimeStamp/TimeSpan、Point、LineString、LinearRing、Polygon 及 MultiGeometry。KML 座標依 KML 順序讀作 `[longitude, latitude, optional altitude]`，轉為 GeoJSON FeatureCollection；保留 Placemark 原始屬性和 KML 文件 metadata，新增資料來源與文件明確提供的發布時間（沒有提供時為 null）。GeoJSON FeatureCollection 會驗證 features/Feature 結構，統計 Feature 數、屬性欄位與 geometry 類型，檢查座標位置是否符合 RFC 7946 的 `[longitude, latitude]` 範圍，再依實際返回的站碼或站名篩選 `46714D`／琉球相關紀錄。`WarningStatus` 保留原值，不猜測代碼意義；最大波高不轉換、不套用未經該服務 schema 核實的單位或門檻。

API 回應通過 ZIP/KMZ 結構、大小限制及 Client ID／Client Secret／Access Token 字串檢查後，先將原始 ZIP bytes 以獨一檔名及 exclusive-create 寫入 `data/raw/marine/`；之後即使 KML XML 或座標解析失敗，原始 ZIP 仍保留。既有檔案不會覆寫。成功圖徵與失敗 Placemark 診斷一併輸出到 `data/processed/marine/` 的 GeoJSON FeatureCollection foreign member。兩類輸出路徑已加入 `.gitignore`。敏感欄位名稱會從轉換結果移除；如果 archive/KML 內含實際憑證字串，安全檢查會拒絕保存。

新增 `--offline-zip` 模式，直接讀取指定本機 ZIP，不檢查或要求 TDX 環境變數，不發出網路請求。離線命令範例：

```powershell
& .\.venv\Scripts\python.exe tests\test_wave_watch_api.py --offline-zip data\raw\marine\你的Wave_Watch檔名.zip
```

程式不輸出 Token、Client ID、Client Secret 或完整 endpoint；不做輪詢。`MaximumWaveHeight` 不換算或套用警戒門檻，`WarningStatus` 只按來源原值列出。沒有命中資料時只報 0 筆匹配，不顯示「安全」。

## 本次 Codex 執行結果

| 檢查 | 實際結果 |
|---|---|
| TDX 憑證與 URL | Codex 執行環境三個變數均未設定；執行 `python tests\\test_wave_watch_api.py` 輸出 `SKIPPED_MISSING_ENV=TDX_CLIENT_ID,TDX_CLIENT_SECRET,TDX_WAVE_WATCH_URL`，程式結束碼 2 |
| Token HTTP 請求 | `TOKEN_REQUEST_ATTEMPTS=0`；未輸出或讀取任何憑證值 |
| Wave Watch API 請求 | `API_REQUEST_ATTEMPTS=0`；HTTP 狀態碼、回傳大小、JSON/GeoJSON 結構、圖徵筆數與小琉球匹配結果均未測 |
| 真實資料快照 | 未建立；沒有用合成資料冒充原始回應 |
| 真實 ZIP/KMZ/KML | 使用者回報座標解析錯誤，但本專題資料夾沒有 ZIP/KMZ/KML bytes；實際 Placemark、路徑與座標文字未能診斷，也未生成真實 GeoJSON |
| ZIP/KMZ/KML 解析測試 | 新增 13 項 Wave Watch 測試（格式 4、KML/archive 9），包括 2D、3D、空高度、換行、多 tuple、空 coordinates、欄位數異常、MultiGeometry 內異常圖徵診斷、離線不需憑證、NetworkLink 拒絕載入、DTD／ENTITY 拒絕、壞 KML 仍先保留 ZIP 及不覆寫檔案；使用合成夾具，不是海象資料 |
| Python 編譯 | `.venv\Scripts\python.exe -m py_compile tests\test_wave_watch_api.py`：通過 |
| 完整單元測試 | `.venv\Scripts\python.exe -m unittest discover -s tests -v`：26 項通過（marine 6、tide 7、Wave Watch 格式／KML 13）；`Ran 26 tests`、`OK` |
| 原始檔先存再解析失敗 | 以暫存 ZIP/KMZ 和不完整 XML 執行整合測試：輸出 `RAW_ZIP_SAVED=...`、`KML_PARSE=FAILED`、`ARCHIVE_PARSE_ERROR=ParseError...`、`RAW_ARCHIVE_RETAINED=True`；驗證 ZIP 仍在暫存測試目錄。此為合成故障測試，不是 TDX 真實檔案 |
| API 憑證 | 單次連線程式仍在缺少 TDX 環境變數時停止；本次沒有讀取或輸出憑證值，也沒有發出 token/API 請求 |
| 原始檔忽略 | `.gitignore` 含 `data/raw/marine/*.zip`、巢狀 KMZ/KML 規則及輸出 GeoJSON 規則；`git check-ignore` 已確認 ZIP 與 GeoJSON 測試路徑會被忽略 |

### 本機 PowerShell 單次測試

在專題目錄的 PowerShell 工作階段設定環境變數（請勿把實際憑證貼到聊天、報告或 Git；URL 已由使用者提供）：

```powershell
$env:TDX_CLIENT_ID = "你的 TDX Client ID"
$env:TDX_CLIENT_SECRET = "你的 TDX Client Secret"
$env:TDX_WAVE_WATCH_URL = "https://tdx.transportdata.tw/api/cwa/api/v1/MED/product/raster/analysis/Wave_Watch"
& .\.venv\Scripts\python.exe tests\test_wave_watch_api.py
```

預期程式只發出一次 token 請求及一次資料請求。每次測試的真實 HTTP 結果仍須以你本機輸出補記；請勿把 Token 或憑證值複製到終端分享、報告或 Git。

## 已完成與未完成項目

**已完成：**保存 V2.2.2 commit/tag；記錄使用者提供的 OAuth、HTTP、ZIP/KMZ member 結果；新增 ZIP/KMZ/KML 離線解析選項；通過 archive 與憑證字串檢查後先保存原始 ZIP，採不覆寫檔名；記錄逐 Placemark 座標錯誤診斷並保留有效圖徵；支援合法 2D/3D、空高度、換行及多座標 tuple；新增測試並以專題 `.venv` 執行，26 項全通過；原始 ZIP 與 GeoJSON 路徑列入 `.gitignore`。

**未完成：**工作目錄缺少使用者回報的原始 ZIP，Codex 執行環境也沒有 TDX 設定；故真實 Placemark 數量、失敗座標原文、46714D、位置、事件時間、WarningStatus 值域及最大波高單位尚未實測，沒有保存或重建真實 ZIP，也未產生真實 GeoJSON。請先將原始 ZIP 放入 `data/raw/marine/`，再執行上述 `--offline-zip` 指令取得診斷。TDX 個別更新頻率與 TTL、服務模組、快取、UI、地圖圖層及安全等級亦未處理。使用者的 HTTP 200／ZIP 辨識結果不代表 KML 已解析成功；未完成項目不視為通過。

## 使用者提供 ZIP：離線解析實測（2026-12-25）

本節是後續取得 ZIP 後的實際結果，取代前文「工作目錄缺少 ZIP」的當時狀態；前文保留為歷史紀錄。執行使用專題 `.venv\Scripts\python.exe` 的 `--offline-zip` 模式，不發出網路請求。

| 項目 | 實際結果 |
|---|---|
| 最新原始 ZIP | `data/raw/marine/tdx_wave_watch_20261225T090734594812Z.zip`，28,516 bytes；未改寫原檔 |
| API／Token 呼叫 | `TOKEN_REQUEST_ATTEMPTS=0`、`API_REQUEST_ATTEMPTS=0` |
| 外層 ZIP／內層檔案 | 內含 `2026-12-25-17_waveWatch.kmz`；KMZ 內含 `waveWatch.kml` |
| Placemark | 原始 20；成功 20；失敗 0 |
| 幾何 | 20 個 `Point`；GeoJSON FeatureCollection 驗證通過；KML/GeoJSON 座標順序為經度、緯度、可選高度 |
| KML 屬性鍵 | `name`、`description`、`style_url`；沒有 `ExtendedData`、`TimeStamp` 或 `TimeSpan`，因此沒有獨立的站碼、WarningStatus、StartTime/EndTime 欄位 |
| 轉換檔 | `data/processed/marine/tdx_wave_watch_20261225T091329037886Z.geojson`；20 筆有效圖徵，原始 Description HTML 保留 |

### 座標錯誤核對

原 ZIP 的 KML `coordinates` 確實採用逗號後空白，例如馬祖浮標 `120.5086,26.3525, 0`、東沙島浮標 `118.8515,21.0781, 0`。舊解析器先以空白切 tuple，因而把 `0` 誤當成另一 tuple。新解析器保留原文供診斷，先將逗號前後空白正規化，再依 tuple 間空白切分；無交換或改動數值。兩筆的實際格式測試均通過。

### 小琉球浮標實測屬性

- KML Placemark 名稱：小琉球浮標；依名稱匹配 1 筆。
- KML 座標：`[120.3778, 22.3169, 0.0]`。KML 沒有 `station_code`／`StationID` 屬性；不把「沒有代碼欄位」記成 API 不含該站。
- 對照 `data/processed/stations.geojson`：站碼 `46714D`，座標 `[120.37777, 22.31694]`。經度差 `+0.00003°`、緯度差 `-0.00004°`，球面距離約 5.41 m。TDX KML 只保留四位小數，與官方站表座標在其四位小數精度下相符，數值並非完全相等。
- KML `description` 中實際文字（來源原文保留於 GeoJSON）：`過去8小時`；`最大示性浪高 0.6 公尺`；`週期 7.5 秒`；`低於長浪警戒`；`長浪標準：週期8秒及浪高1.5公尺`；`更新時間：12月25日16時00分`。
- KML 的 `style_url` 為 `#OK`，未將它解讀為警示狀態或安全等級。
- 時間限制：描述只有月日與時分，沒有年份、時區、秒，也沒有明確 StartTime/EndTime。`過去8小時` 是描述中的文字，不是結構化事件區間欄位。

### 官方定義核對與限制

中央氣象署的「長浪即時訊息」官方定義為：沿岸資料浮標觀測到波浪平均週期 **大於 8 秒**，且示性波高 **大於或等於 1.5 公尺**時發布。[中央氣象署警特報種類及定義](https://www.cwa.gov.tw/Data/prevent/alert_color.pdf)。這是官方訊息發布門檻；KML Description 本身顯示「週期 7.5 秒」、「最大示性浪高 0.6 公尺」及文字「低於長浪警戒」，這些是來源提供的實際展示值與文字，沒有自行套用顏色或建立安全分級。

中央氣象署資料標準對「最大浪高」的通用說明是：在採樣期間將水位譜轉為水位時間序列，以零上切法求取最大浪高，單位公尺。[中央氣象署資料標準](https://opendata.cwa.gov.tw/opendatadoc/insrtuction/CWA_Data_Standard.pdf)。但本份 TDX KML 沒有 `MaximumWaveHeight` 欄位或服務專屬 schema；其 Description 明確寫作「最大示性浪高」，故報告只保留原標籤和值 `0.6 公尺`，不聲稱已證明 TDX 欄位與標準欄位定義完全等同。TDX 公開服務頁列出「長浪監測 1.0.0」，但未在頁面提供該回應的欄位 schema 或代碼表。[TDX CWA 服務頁](https://tdx.transportdata.tw/data-service/cwa)。

### 本輪程式驗證

- `py_compile tests\test_wave_watch_api.py`：通過。
- `python -m unittest discover -s tests -v`：28 項通過（marine 6、tide 7、Wave Watch 15），`Ran 28 tests`、`OK`。
- 離線 ZIP 解析：`KML_PARSE=OK`、`RAW_PLACEMARK_COUNT=20`、`SUCCESSFUL_PLACEMARK_COUNT=20`、`FAILED_PLACEMARK_COUNT=0`、`FEATURE_COLLECTION_VALID=True`、`LIUQIU_MATCH_COUNT=1`。
- `STATION_CODE_46714D_MATCH=NOT_PRESENT_IN_KML_PROPERTIES`：代碼未出現在 KML 屬性中；另外已依名稱及 `stations.geojson` 的站碼／位置完成比對。
- Token 與 API 請求計數均為 0；沒有修改 `app.py`，沒有執行 Git 或部署。

## V2.2.3 正式服務與介面整合

### 實作內容

- 新增 `services/wave_watch_api.py`，正式 App 不依賴 `tests` 內程式。以 Python 標準函式庫處理 OAuth、ZIP/KMZ/KML、HTML 純文字解析、GeoJSON 驗證及 CWA 站表對照；沒有新增套件。
- OAuth Token 與長浪資料各自有程序共用快取及鎖。Token 依 API 的 `expires_in` 計算可用期限，最長使用 60 秒更新緩衝；資料 TTL 預設 3600 秒，可用 `WAVE_WATCH_TTL_SECONDS` 調整。TDX 尚未公布本服務更新頻率，3600 秒是專案設計決策。
- API 錯誤時保留最後成功解析資料並回傳 `stale=True`。憑證尚未設定時顯示「尚未設定」，不影響 CWA 海象及潮汐服務。Token、Client ID、Client Secret 不放入資料或 UI；服務來源欄位使用固定公開 API URL，不保存環境變數可能帶入的查詢參數。
- Page 初次載入時分別讀取三個服務的快取；切頁籤或選景點不會重新觸發更新。海象、潮汐、長浪手動更新分別呼叫自己的服務。
- 新增第四頁「長浪監測」，呈現原始狀態文字、最大示性浪高、週期、原始更新時間、最後成功擷取時間、來源與限制。KML description 先解析成純文字／欄位，未直接渲染原始 HTML。
- 地圖新增預設開啟的長浪監測圖層，只顯示名稱匹配小琉球的實際圖徵；點擊後在資訊欄顯示監測內容。TDX 藍色小點以原始 TDX 座標疊在 CWA 橘色站點附近，保留雙方 GeoJSON 座標，並註明約 5.4 m 的對照差距。TDX 原始 feature 不新增站碼欄位；`46714D` 僅在對照 metadata 中註明來自 CWA `stations.geojson`。

### V2.2.3 驗證結果

- `.venv\Scripts\python.exe -m py_compile app.py services\wave_watch_api.py tests\test_wave_watch_api.py tests\test_wave_watch_service.py`：通過。
- `.venv\Scripts\python.exe -m unittest discover -s tests -v`：**37 項通過**（marine 6、tide 7、Wave Watch parser 15、Wave Watch service 9），`Ran 37 tests`、`OK`。
- 長浪服務測試涵蓋 Token 快取與過期更新、Token 併發去重、資料 TTL 與失敗回退、ZIP/KMZ/KML 轉換、原始描述狀態保留、KML 座標正規化、站名與 46714D 位置對照、沒有小琉球資料時不報「無警示」，以及 CWA／潮汐／長浪快取彼此獨立。
- 以既有 28,516-byte ZIP 呼叫正式 `services.wave_watch_api.parse_archive` 離線解析：20 個 Placemark、20 個 Point 成功、0 個失敗、小琉球匹配 1 筆；值為 0.6 m、7.5 s、原始狀態「低於長浪警戒」、原始更新時間「更新時間：12月25日16時00分」。這是既有快照離線驗證，不是本輪即時 API 結果。
- 本輪沒有啟動瀏覽器做視覺驗收，也沒有執行即時 TDX HTTP 測試；因此第四頁的實際瀏覽器排版、Leaflet 點擊與真實憑證連線仍待本機驗收。單元測試不代表這些 UI／網路項目已通過。
- 沒有修改 requirements、沒有修改 HW04，沒有執行 Git commit、push 或 Render 部署。

## 使用者本機瀏覽器驗收紀錄（V2.2.3）

以下為使用者回報的初步驗收，不是 Codex 端重新開啟瀏覽器所得：

- 四個功能頁面均可顯示。
- 中央氣象署即時海象、琉球鄉潮汐預報及 TDX 長浪監測均成功取得資料。
- 這是使用者提供的本機驗收結果；未附本輪瀏覽器截圖或 API 終端輸出，因此不在本報告新增未提供的數值或時間。
- API 更新彼此隔離、切換景點／頁籤的請求次數、手機版排版與真實多人使用尚未完成實測，維持待驗證。

### V2.2.3 版本保存驗證

- README 已更新四頁功能、環境變數啟動方式、服務 TTL 及使用限制。
- `.venv` 為 Python 3.12.10；`py_compile` 通過。
- `unittest discover -s tests -v`：37 項測試通過。
- 待提交檔案需以明確路徑 stage。API 金鑰、TDX 憑證／Token、原始 API 回應及 `.venv` 排除於 Git；這些敏感資料與使用者私密憑證值不寫入報告。
