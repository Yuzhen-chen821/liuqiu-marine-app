# Web App 第一版驗證紀錄

日期：2026-12-24。此報告只記錄實際執行；未經瀏覽器確認的項目標示未測。介面優化追加紀錄見下節。

## 環境與相容性

- HW04 固定依賴：Solara 1.62.1、Pandas 2.3.3、Leafmap 0.63.1；課堂程式使用 `ipyleaflet.TileLayer` 與 `leafmap.leafmap.Map`，國土測繪中心 WMTS：`https://wmts.nlsc.gov.tw/wmts/EMAP/default/EPSG:3857/{z}/{y}/{x}`。
- 專案 requirements 固定 Solara 1.62.1、Leafmap 0.63.1、ipyleaflet 0.20.0（HW04 環境實際版本）。
- 可用測試直譯器：HW04 `.venv\Scripts\python.exe`，Python 3.14.5。沒有可用 Python 3.12；未安裝 Python、未修改 HW04 環境。
- Dockerfile 使用 Python 3.12 slim，實際 Docker 建置尚未執行。

## 實際測試

| 項目 | 結果 | 證據／說明 |
|---|---|---|
| Python 編譯 | 通過 | `python.exe -m py_compile app.py` 成功，無錯誤輸出 |
| 模組載入與資料筆數 | 通過 | 輸出：`APP_IMPORT_OK attractions=6 stations=1 coral=2 reads={'attractions': 1, 'stations': 1, 'coral': 1}` |
| Solara server 啟動 | 部分通過 | CLI 輸出 `Solara server is starting at http://127.0.0.1:8765` |
| 瀏覽器開啟頁面／截圖 | 未通過 | CUA 瀏覽器回報 `net::ERR_CONNECTION_TIMED_OUT`，無可保存的成功頁面截圖 |
| 地圖初始範圍、底圖實際載入與點位人工檢視 | 未測 | 頁面無法由瀏覽器工具連線，不能宣稱 WMTS 圖磚已顯示 |
| 地圖圖層數及點位 | 程式資料檢查通過 | GeoJSON 載入數為 6、1、2；畫面實際渲染未測 |
| 選單切換、地圖點擊同步、連續切換十次 | 未測 | 需要瀏覽器頁面互動 |
| 三個圖層開關 | 未測 | 需要瀏覽器頁面互動 |
| 手機版無水平捲動 | 未測 | 需要窄視窗瀏覽器檢查 |
| 切換時不重新讀檔 | 程式結構檢查通過 | 三個 `load_geojson` 呼叫位於模組層級，元件事件不呼叫讀檔；唯頁面互動本身未測 |
| 不同使用者狀態隔離 | 程式結構檢查通過 | 選取與圖層開關使用 `solara.use_state`；多瀏覽器使用者情境未測 |

## 目前實作

`app.py` 讀取已確認的三份 GeoJSON，建立景點、浮標與珊瑚監測圖層；景點與浮標預設開啟、珊瑚預設關閉。右側資訊區由景點資料動態生成。地圖會依選定景點的座標建立中心點；景點 GeoJSON 點擊回呼會更新景點狀態。CSS 以桌面雙欄、窄螢幕單欄呈現。

## 修正前後差異與限制

- 相較於原始課堂專案，本專案單獨使用其已驗證依賴版本，未更動 HW04/HW05。
- 靜態資料只在模組載入時解析一次，並記錄載入計數為每份 1 次。
- 互動地圖及響應式 CSS 已實作，但因本機瀏覽器連線逾時，所有需要實際畫面操作的要求仍未驗證；目前沒有成功截圖可附。
- Leafmap 重新建立元件時會重建地圖物件，應用於 Solara 重繪時的實際穩定性尚未經瀏覽器連續操作確認。
- Python 3.14.5 可完成編譯與模組匯入；與 Render Python 3.12 的執行相容性及 Docker 建置仍待驗證。

## 介面優化追加測試

- 修改範圍：僅 `app.py`。標題改深海藍；桌面網格約 65/35；圖層勾選區 flex 橫排並可換行；地圖高度固定 525px、窄螢幕 500px；加入 overflow-x clip；增加全螢幕與比例尺控制並移除 Leafmap toolbar；簡介先顯示 180 字並以 Details 展開原文。
- 執行 `py_compile app.py`：通過。
- 匯入並建立地圖：通過，輸出 `MAP_OK 100% 525px controls 9`。
- 模組資料讀取計數：`{'attractions': 1, 'stations': 1, 'coral': 1}`，切換狀態不呼叫讀檔。
- 使用者提供的終端截圖顯示啟動時發生 `[Errno 10048]`，無法綁定 `127.0.0.1:8766`，表示當時已有程序占用該連接埠；截圖後執行唯讀監聽查詢沒有返回占用程序資料，當下狀態無法確認。請在 VS Code 既有整合終端停止原先伺服器（Ctrl+C），或保留既有程序並直接瀏覽其頁面；不要再啟動第二份 8766 伺服器。
- 本次工具啟動程序回報 starting，但 Edge 實際顯示 `ERR_CONNECTION_REFUSED`；綜合使用者截圖，不將其記為成功啟動。沒有由本次瀏覽器互動驗證畫面。
- 因頁面無法連線：桌面／手機實際截圖、選單同步、地圖點擊同步、三圖層獨立開關、連續十次切換標記累加、多使用者隔離均未測。沒有可提供的成功畫面截圖。
