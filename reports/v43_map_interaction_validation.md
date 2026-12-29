# V4.3 地圖互動查詢驗證

## 實作內容

- 「海岸遊憩地圖」及「空間分析」預設均不選取任何點位，面板提示「請點選地圖上的景點或監測點，以查看詳細資料」。景點下拉選單與地圖景點點選共用 typed selection key；清除按鈕清空選取。
- 選取點位以黃金色填色、深色外框及較大半徑高亮。海岸遊憩地圖依類型顯示觀光署景點、CWA 浮標（既有 marine snapshot）、TDX 長浪監測（既有 wave snapshot）或海洋保育署珊瑚監測資料。沒有來源值時顯示「暫無資料」。
- 空間分析頁只有在選取景點且距離線開啟時才繪製該景點至浮標的線；未選取或選到監測浮標時不繪線。既有 Buffer、海岸朝向、波向、距離與夾角分析表保留。
- map widget 透過每個 Solara component session 的 `use_memo` 建立並持續重用；選取及圖層切換只更新現有 widget 的 overlay layers，不重建底圖 Map model。選取狀態放在 Page 的 `use_state`，沒有模組層共用選取變數。API 快取及取資料程式未改動。
- 兩個 GeoJSON 監測點可能重疊，加入 CWA 浮標／TDX 長浪的明確面板選擇按鈕；兩套點位仍使用既有來源座標。Buffer、行政區面與邊界線、法線、波向箭頭及距離線皆設為 Leaflet `interactive: false`；景點及監測點仍可互動。
- CSS 保留手機版單欄 `map-layout`，資訊面板排列在地圖後方並可觸控點選。

## 測試與檢查

新增 `tests/test_map_interaction.py`，9 個案例涵蓋：ipyleaflet GeoJSON callback 註冊與事件 payload、ID 字串一致性、地圖點選與下拉同步、清除及初始提示、同位置浮標／長浪 typed key 區別、0 值與缺值呈現、兩個獨立模擬 session 的選取隔離、API getter 不呼叫、裝飾圖層互動設定、widget 重用，以及空間分析可點圖層位於裝飾圖層上方。

V4.3.1 修正前的根因是使用 `GeoJSON(..., on_click=callback)` 註冊事件。專題安裝的 ipyleaflet 0.20.0 中 `on_click` 是註冊方法而不是 GeoJSON constructor trait；traitlets 接受未知 constructor 關鍵字但不會掛上 callback，因此點擊沒有事件處理器。ipyleaflet 將點擊內容以關鍵字傳入 callback，包含 `event`、`feature` 及可選 metadata。修正後先建立 GeoJSON，再呼叫 `layer.on_click(callback)`，handler 明確接收 `(event, feature, **metadata)`。

空間分析頁另將行政區面、代理岸線、法線、波向箭頭及距離線設為非互動，並把可點景點／浮標圖層放在裝飾圖層之後。六頁面各自使用 Page 內的 Solara reactive state；沒有將選取狀態放入模組全域。修正大福漁港摘要以穩定 ID 對應分析列，避免來源名稱括號字元不同時造成 `StopIteration`。

V4.3.1 檢查結果：使用專題 Python 3.12.10 `.venv`，`py_compile` 通過；完整 `unittest discover` 為 82 項通過；`git diff --check` 通過。追加測試以真實 ipyleaflet 0.20.0 GeoJSON 呼叫 dispatcher，確認註冊後 callback 收到 feature；另檢查空間分析可點圖層順序。API getter mock 均確認選取、清除及圖層同步不觸發 API。

## V4.3.1 本機瀏覽器實測

- 以專題 `.venv` 在 `http://127.0.0.1:8791/` 啟動 Solara；HTTP 回應 200、`text/html`。測試子程序的 `CWA_API_KEY`、TDX Client ID、Secret 與 URL 環境變數均清除，所以本次 UI 測試未呼叫即時 API。8783 原測試連接埠被占用，改用可啟動且可連線的 8791；沒有再嘗試佔用中的 8783。
- 「海岸遊憩地圖」點擊「美人洞」圖示後，選單顯示「美人洞」，資訊面板列出景點類型、座標 `120.3732, 22.35379`、座標用途、資料更新、簡介及來源；畫面出現高亮點。debug log 記錄 `source=map:attraction`、實際景點 ID `Attraction_A15010400H_000432` 及 `feature_found=True`。
- 地圖下拉改選「花瓶岩」後選單與資訊面板顯示同一景點，debug log 記錄 dropdown ID `Attraction_A15010400H_000461` 及 `feature_found=True`。清除按鈕將選單重設為「未選取景點」並顯示初始提示。珊瑚圖層實測由關閉切換為開啟，checkbox 狀態由 0 變 1。
- 「空間分析」頁的 GeoJSON 景點點擊實際記錄 ID `Attraction_A15010400H_000487`；log 記錄 `source=map:spatial_attraction` 及資訊面板 `feature_found=True`。下拉選「花瓶岩」記錄 `source=spatial_dropdown`、ID `Attraction_A15010400H_000461`、面板 `feature_found=True`；清除後選單回到「未選取景點」，面板回到提示。因 Solara 異步重繪，立即讀取的單次 AX snapshot 曾短暫保留前一筆摘要；後續畫面與 log 顯示新選取或清除已完成。
- 本次執行時未設定 TDX 憑證與資料快照，因此重疊點位選擇區只顯示 CWA 按鈕；TDX 重疊選擇按鈕沒有條件顯示，故 TDX 按鈕瀏覽器實測未測。先前 V4.3 測試紀錄曾實測 CWA 按鈕；本次環境未取得真實 CWA 數值，不將缺值狀態標成資料 API 成功。
- 選取及清除事件的實際 log 顯示只有 session state、選取面板與 map overlays 更新。測試環境憑證已清空，且單元測試 mock 三個 API getter 並確認未呼叫；切換景點不增加 API 請求。
- 完整測試終端輸出保存於 `reports/v43_unit_test_output.txt`；本機 Solara 標準輸出及錯誤輸出保存於 `reports/v43_solara_stdout.log` 與 `reports/v43_solara_stderr.log`。紀錄只含互動來源、景點 ID、選取結果及圖層狀態，沒有憑證或 Token。

## 仍未驗證

手機實機操作與真實多人並行 session 未測；本次也未以有效 TDX 快照驗證 TDX 重疊點位按鈕。這些項目不標示為通過。桌面版兩頁的點擊、下拉、面板更新、清除及圖層切換已有本機瀏覽器與 credential-free debug log 證據。

## 原有注意事項

本次未驗證手機實機觸控、真實多人並行 session、TDX snapshot 存在時的重疊來源按鈕，以及不同尺寸下全部圖層的點位遮擋情況。桌面瀏覽器已實測兩頁的景點點擊、下拉同步、資訊面板、清除與珊瑚圖層切換；CWA 重疊來源按鈕曾在 V4.3 本機驗收紀錄中通過。TDX 按鈕需要可用 TDX snapshot 才會顯示，本次未提供該資料。

本次未 commit、push 或部署。既有點位幾何、觀測資料及 V4.2 分析沒有修改；互動不增加資料 API 呼叫。地圖資料與海象指標的既有限制仍適用，地圖選取不代表風險或安全判定。
