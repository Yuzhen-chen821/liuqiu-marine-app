# 小琉球海象與海岸遊憩安全監控平台

V2.1 使用 Solara、Leafmap（ipyleaflet 後端）及中央氣象署 O-B0075-001，顯示小琉球浮標海象觀測與靜態地圖資料。頁面呈現浪高、波浪週期、波向、風速、風向及海水溫度；沒有即時值時顯示「暫無資料」。本專題不提供海岸安全等級或下水建議。

## 本機啟動

使用 Python 3.12，安裝 `requirements.txt` 後，在 PowerShell 設定目前工作階段的 CWA 金鑰並啟動：

```powershell
$env:CWA_API_KEY = "你的中央氣象署 API 金鑰"
.\.venv\Scripts\python.exe -m solara run app.py --host 127.0.0.1 --port 8769
```

API 金鑰只由 `services/marine_api.py` 從環境變數讀取，不要寫入程式、報告、`.env` 或 Git。服務以程序記憶體共用 900 秒快取；手動更新會強制重新擷取。

## 資料與來源

- 6 筆景點及整理結果：交通部觀光署「景點－觀光資訊資料庫」，政府資料開放授權條款第 1 版；需標示來源。
- 小琉球浮標：中央氣象署 O-B0075-001，測站 46714D。
- 2 筆珊瑚監測點：海洋保育署來源，預設關閉。
- 底圖：內政部國土測繪中心 WMTS。

原始資料授權與驗證紀錄見 `reports/data_sources.md`、`reports/data_validation_v3.md` 及 `reports/marine_api_validation.md`。CWA 原始 API 快照保留在本機作查核，但因資料集頁標示為「氣象資料開放平台使用規範」、本次無法核實快照再散布條件，Git 忽略 `data/raw/marine/*.json`。觀光署 ZIP 依其資料集頁標示的政府資料開放授權條款第 1 版納入。

## 測試

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_marine_service -v
.\.venv\Scripts\python.exe tests.test_marine_api.py
```

`test_marine_service.py` 使用程式內的小型結構測試夾具，僅驗證資料解析與缺值邏輯，不是即時或歷史海象資料。API 單次測試需先在環境變數設定 `CWA_API_KEY`。快取、API 測試及驗收結果見 `reports/marine_api_validation.md`。
