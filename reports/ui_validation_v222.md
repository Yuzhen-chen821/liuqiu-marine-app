# V2.2.2 介面重構驗證紀錄

日期：2026-12-25（臺灣時間）
執行環境：專題 `.venv`，Python 3.12.10
狀態：介面程式已修改；瀏覽器端互動驗收尚未完成。本版尚未建立 commit。

## 變更摘要

- 將現有功能整理為「即時監測」、「海岸遊憩地圖」及「潮汐預報」三個分頁。
- 即時監測頁保留六項海象卡片、觀測時間、擷取時間、狀態、下一次滿乾潮摘要及海象專用更新按鈕。
- 地圖頁保留六個景點、浮標及兩個珊瑚監測點、圖層開關、中文景點名稱選單、資訊區與資料來源。
- 潮汐頁保留滿乾潮摘要、事件表、實際事件點圖及潮汐專用更新按鈕。
- 圖表使用臺灣時間、每六小時刻度、滿潮藍色、乾潮橘色及 0 cm 基準線；只繪製事件點，不連接或插值。
- 時間顯示格式調整為 `YYYY/MM/DD HH:mm:ss`，不顯示微秒或 CST 字樣。
- 加入彈性卡片欄數與手機垂直地圖版面 CSS；未使用 `overflow:hidden` 掩蓋溢出。
- 海象與潮汐仍分別呼叫原有服務及快取。分頁切換和景點選擇沒有呼叫強制更新函式。

## 實際執行結果

| 檢查 | 實際結果 | 狀態 |
|---|---|---|
| Python 編譯 | `.venv\\Scripts\\python.exe -m py_compile app.py services\\marine_api.py services\\tide_api.py tests\\test_tide_service.py`，結束碼 0，沒有錯誤輸出 | 通過 |
| 既有單元測試 | `python -m unittest discover -s tests -v`：Ran 13 tests；OK。海象 6 項、潮汐 7 項 | 通過 |
| 模組載入 | `import app` 成功；Solara `Tabs`/`Tab` 可用 | 通過 |
| GeoJSON 點位數 | 海岸景點 6、浮標 1、珊瑚監測點 2，與預期相符 | 通過 |
| 地圖控制項 | 實際建立地圖後控制項為 `ZoomControl`, `AttributionControl`, `FullScreenControl`, `ScaleControl`, `LayersControl`；各必要控制項僅一個，沒有繪圖控制項 | 通過 |
| 圖表輸出 | 以兩筆明確測試事件檢查 SVG：事件圓點數為 2、含 `0 cm`、含臺灣時間文字、沒有 `CST` | 通過（函式輸出檢查，非瀏覽器視覺驗收） |
| 靜態資料讀取方式 | 模組層級載入；本次 app 匯入時 `READ_COUNTS` 為 attractions/stations/coral 各 1 | 通過（載入方式檢查） |
| API Key | Codex 執行環境 `CWA_API_KEY_SET=False`；本次未呼叫即時 API | 未測即時 API |
| Solara 本機啟動 | 嘗試在 8770 啟動，Solara 回報 `WinError 10048`，無法綁定 `127.0.0.1:8770`。啟動前的連接埠檢查未列出監聽者；原因尚未確認 | 未通過／未能啟動 |

## 尚未完成的瀏覽器驗收

由於本次 Solara 未能綁定測試連接埠，以下項目沒有實際瀏覽器操作，不列為通過：

- 三個分頁來回切換十次及切換後內容顯示。
- 景點選單切換十次、地圖移動、資訊同步及直接點擊地圖標記同步。
- 三類圖層在瀏覽器中的開關操作。
- 地圖容器及頁面在桌面、手機尺寸下的水平溢出檢查。
- 海象手動更新只觸發海象 API、潮汐更新只觸發潮汐 API的瀏覽器驗收。
- 透過瀏覽器實際核對 API 呼叫次數是否因分頁或景點切換增加。
- 不同使用者間的選取狀態隔離。

## 頁籤容器修正追記

日期：2026-12-25（臺灣時間）

- 移除 `solara.lab.Tabs` / `solara.lab.Tab`。它們屬於實驗性元件，內容會由 Tabs 元件內部轉成 Vuetify Window；這讓導覽與內容共用同一元件樹，不利於目前的版面隔離與診斷。
- 改用獨立 `.page-navigation` 容器放三個 Solara 按鈕，`.page-content` 是其後的兄弟容器，使用 `active_tab` 條件渲染 `MarineTab`、`MapTab`、`TideTab`。頁面內容因此不再是導覽列容器的子項。
- CSS 為導覽容器設定可換行 flex；內容容器明確使用 `display:block; width:100%; max-width:100%; min-width:0`。沒有用 `overflow:hidden` 遮住溢出。
- 重新執行 py_compile：成功。重新執行既有測試：13 項通過（OK）。
- 透過 VS Code 整合式瀏覽器的可存取樹，修正前當時載入的頁面確實使用三個 tab item，且包含海象卡片內容；這不是使用者描述的裁切畫面。重新載入之後瀏覽器回報 `ERR_CONNECTION_REFUSED (-102)`。從本執行環境對 `http://127.0.0.1:8771` 的請求也得到連線拒絕。
- 因為 8771 目前無回應，無法確認修正後檔案已由使用者的 Solara 程序載入，也無法讀取已停止程序的終端 traceback 或瀏覽器 Console 錯誤。三頁實際切換及版面修正仍未標記通過。

目前磁碟上的 `app.py` 已移除 lab Tabs 用法；瀏覽器修正驗收需要在專題目錄以 Python 3.12.10 `.venv` 重新啟動 Solara 後再確認。

## 使用者後續驗收補記

使用者後續確認 V2.2.2 三個頁籤可正常反覆切換。未提供具體切換次數，因此記為「使用者確認反覆切換正常」，不記為已獨立執行十次測試。手機版、真實多人及分頁／景點操作期間的 API 呼叫次數仍未驗證。

程式中兩個更新按鈕分別只呼叫 `get_marine_data(force_refresh=True)` 與 `get_tide_data(force_refresh=True)`；此為程式碼檢查，不等同於瀏覽器端更新測試。既有 13 項服務測試通過，其中包含兩服務各自快取、併發及回退測試，但不替代真實多人介面測試。

## 本機驗收建議

先確認預定連接埠未被占用，再於專題目錄 PowerShell 執行：

```powershell
.\.venv\Scripts\Activate.ps1
solara run app.py --host 127.0.0.1 --port 8769
```

若要實測即時 API，先在同一個 PowerShell 工作階段設定 `CWA_API_KEY`，不要把金鑰貼入報告或程式碼。驗收時分別操作兩個更新按鈕並記錄頁面顯示的各自呼叫次數。手機版需使用瀏覽器裝置模擬或真實手機確認。
