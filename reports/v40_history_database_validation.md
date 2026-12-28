# V4.0 歷史海象資料庫建置與驗證

## 摘要

已建立小琉球浮標 `46714D` 的本機 DuckDB 歷史資料庫。將 O-B0075-002 ZIP 內同名 XML 的 721 筆逐時紀錄，與兩份內容相同的 O-B0075-001 快照（各 49 筆）合併。資料庫保留 **721 個唯一測站／觀測時間鍵**，期間為 **2026-11-27 23:00 至 2026-12-27 23:00（Asia/Taipei，UTC+08）**。完整時距連續逐時，缺時 0。

兩個 O-B0075-001 快照均與 O-B0075-002 的 49 個時間鍵重疊。48 個鍵的六項主要數值相同；另在 `2026-12-22T23:00:00+08:00`，O-B0075-001 六欄均為缺值而 O-B0075-002 有值。依明確來源優先序保留 O-B0075-002 數值，兩份 O-B0075-001 原始版本均記入修訂稽核表。缺值保持 SQL `NULL`，沒有補 0 或插值。

## 1. 資料來源與檔案盤點

| 輸入 | 格式／大小 | 本次處理 |
|---|---:|---|
| `data/raw/marine_history/O-B0075-002.zip` | ZIP，41,944,095 bytes（約 40.0 MiB） | 讀取其中 `46714D.xml`，721 筆；未解壓覆寫原始檔 |
| `data/raw/marine/20261224_235701/O-B0075-001.json` | JSON，1,782,063 bytes | 篩選 46714D，49 筆 |
| `data/raw/marine/cwa_buoy_observation.json` | JSON，1,769,464 bytes | 篩選 46714D，49 筆；與上列 001 快照觀測內容逐筆相同 |

O-B0075-002 是中央氣象署「海象監測資料－30天浮標站與潮位站海況監測資料」，資料集標示每日更新、免費，授權方式為氣象資料開放平台使用規範。[中央氣象署 O-B0075-002 資料集](https://opendata.cwa.gov.tw/dataset/all/O-B0075-002) 本次原始 ZIP 由研究者放入專題資料夾；本程式未使用會員授權碼、未呼叫 API、未再下載資料。後續公開成果應依 CWA 使用規範標註來源；如要再散布原始 ZIP，應另依官方規範確認適用條件。[CWA 平台使用說明](https://opendata.cwa.gov.tw/devManual/description)

ZIP 包含多個測站 XML，本次只讀 `46714D.xml`，依檔名與資料內 `StationID=46714D` 篩選。XML 的 CWA `Sent` 為 `2026-12-28T01:45:59+08:00`；這是來源訊息時間，不等同本機匯入時間。程式另外記錄每批匯入時間、檔案 SHA-256、來源產品與路徑。

## 2. 合併、唯一鍵及重複／衝突處理

唯一鍵為 `(station_id, observed_at)`；`observed_at` 以有時區的 TIMESTAMPTZ 比較，另保留來源原始時間字串。初次合併的來源列數為 721 + 49 + 49 = 819，去重後 721 筆，故 98 筆為重複鍵到達。兩份 O-B0075-001 快照自身相同；它們各自都與 O-B0075-002 有一筆同鍵值差異，對應同一個唯一時間鍵。

衝突決策採固定來源優先序：**O-B0075-002 高於 O-B0075-001**；同一產品如 CWA 發布時間較新，才可更新相同鍵。兩邊完整 payload、hash、採用來源及決策存入 `observation_revisions`。本批差異值如下：

| 欄位 | O-B0075-001 | O-B0075-002 保留值 |
|---|---:|---:|
| 浪高 | 缺值 | 0.9 m |
| 波浪週期 | 缺值 | 6.4 s |
| 波向 | 缺值 | 168° |
| 風速 | 缺值 | 1.5 m/s |
| 風向 | 缺值 | 319° |
| 海水溫度 | 缺值 | 26.7 °C |

重複匯入會新增一筆匯入批次稽核紀錄，但不新增觀測列；同一組已記錄的版本差異也不重複塞入修訂表。兩次實際重跑後，觀測列仍為 721；合成測試另驗證主表及修訂紀錄冪等。

## 3. 時間完整性與欄位缺值

| 檢查 | 結果 |
|---|---:|
| 原始 O-B0075-002 小琉球紀錄 | 721 |
| O-B0075-001 快照 | 49 × 2（兩檔觀測列相同） |
| 初次合併來源列 | 819 |
| 重複鍵到達數 | 98 |
| 唯一鍵／資料列 | 721 |
| 重疊值差異 | 1 個唯一時間鍵；O-B0075-001 有兩份相同快照 |
| 最早／最晚時間 | 2026-11-27 23:00 至 2026-12-27 23:00 +08:00 |
| 觀測間隔 | 720 個間隔皆為 1 小時 |
| 預期時次／缺漏時次 | 721／0 |
| 基本值域檢查 | 負浪高、非正波週期、負風速、方向超出 0–360° 均為 0 |

欄位缺值由合併後主表計算。缺值比率以 721 筆為分母；缺值均為 SQL NULL，不以 0 代表。

| 欄位 | 有值 | 缺值 | 缺值率 |
|---|---:|---:|---:|
| 浪高 `wave_height_m` | 717 | 4 | 0.55% |
| 波浪週期 `wave_period_s` | 717 | 4 | 0.55% |
| 波向 `wave_direction_deg` | 717 | 4 | 0.55% |
| 風速 `wind_speed_ms` | 694 | 27 | 3.74% |
| 風向 `wind_direction_deg` | 694 | 27 | 3.74% |
| 海水溫度 `sea_temperature_c` | 718 | 3 | 0.42% |

## 4. 欄位定義與全期間統計

欄位名稱、描述和單位讀自 `46714D.xml` 的 CWA `WeatherElement` metadata。方向平均採圓形平均：對角度的正弦與餘弦分量分別取平均，再以 `atan2` 換回角度；沒有直接算術平均。方向最小／最大仍是原始觀測角度端點，跨越 0° 的資料不應把此範圍當作線性方向跨度。原始角度（包括風向 360°）保留不改。

| 指標 | 定義／單位 | 有效數 | 平均（方向為圓形平均） | 最小 | 最大 |
|---|---|---:|---:|---:|---:|
| 浪高 | 浪高，m | 717 | 0.611576 m | 0.3 m | 1.4 m |
| 波浪週期 | 週期，second | 717 | 5.083264 s | 3.6 s | 7.5 s |
| 波向 | 來源方向，degree | 717 | 180.226° | 56° | 292° |
| 風速 | 平均風風速，m/s | 694 | 4.002594 m/s | 1.1 m/s | 10.6 m/s |
| 風向 | 來源方向，degree | 694 | 359.910° | 1° | 360° |
| 海水溫度 | Degree Celsius | 718 | 26.613788 °C | 25.2 °C | 27.4 °C |

## 5. DuckDB 資料庫與實際查詢

資料庫：`data/processed/marine_history/marine_history.duckdb`，檔案大小 **2,371,584 bytes（約 2.26 MiB）**。執行環境 `.venv` 的 DuckDB 版本為 **2.0.1**，已在 `requirements.txt` 固定為 `duckdb==2.0.1`。

| 資料表 | 筆數 | 用途 |
|---|---:|---|
| `marine_observations` | 721 | 去重後觀測值、原始時間、來源檔、hash、批次及匯入時間 |
| `observation_ingest_runs` | 9 | 三個來源匯入加上兩次完整冪等重跑的批次結果 |
| `observation_revisions` | 2 | 同一衝突鍵對應兩份 O-B0075-001 快照的來源差異紀錄 |

目前匯入紀錄包含三次完整批次（第一次建置與兩次重跑），所以批次 `filtered_raw_records` 加總為 2,457。第一次建置插入 721 筆，記 98 次重複鍵到達及 2 次衝突來源到達；每次重跑插入 0 筆、記 817 次重複到達及 2 次衝突來源到達。觀測表一直維持 721 筆，修訂表維持兩個來源快照稽核列。重跑會增加匯入批次列，這是稽核功能；不代表觀測表有重複資料。

### 日期區間查詢

日期時間查詢採半開區間 `[start, end)`；ISO 日期若只有年月日，解讀成臺北時間當日 00:00。帶時間的參數必須明確附時區。查詢均使用 DuckDB `?` 參數，不把使用者輸入拼進 SQL。

```python
from services.marine_history import open_history_database, query_observations

conn = open_history_database("data/processed/marine_history/marine_history.duckdb")
rows = query_observations(conn, "46714D", "2026-12-27", "2026-12-28")
print(len(rows), rows[0]["observed_at_raw"], rows[-1]["observed_at_raw"])
conn.close()
```

實際結果：`24` 筆，首筆 `2026-12-27T00:00:00+08:00`，末筆 `2026-12-27T23:00:00+08:00`。

### 每日與每月統計

```python
from services.marine_history import daily_statistics, monthly_statistics

daily = daily_statistics(conn, "46714D", "2026-12-27", "2026-12-28")
monthly = monthly_statistics(conn, "46714D", "2026-11-27", "2026-12-28")
```

實際結果：2026-12-27 有 24 筆，平均浪高 0.533333 m、平均週期 5.283333 s、波向圓形平均 182.469°、平均風速 3.570833 m/s、風向圓形平均 348.392°、平均海水溫度 26.558333 °C。全期間按臺北當地月分組為 2026-11 **73 筆**、2026-12 **648 筆**。匯總同時輸出各欄有效值數，缺值不參與平均值。

### 波向分布

```python
from services.marine_history import wave_direction_distribution

wave_bins = wave_direction_distribution(conn, "46714D", "2026-11-27", "2026-12-28")
```

實際 16 方位分布中有觀測的扇區為：NE 1、E 7、ESE 7、SE 78、SSE 306、S 127、SSW 53、SW 39、WSW 53、W 43、WNW 3 筆；合計 717 筆有效波向。方位依角度每 22.5° 分箱，0°／360°歸北向扇區。

## 6. 可重現程式與測試

- `services/marine_history.py`：O-B0075-001 JSON／O-B0075-002 ZIP XML 解析、DuckDB schema、去重與修訂追蹤、唯讀查詢、每日／每月統計及波向分布。
- `scripts/import_marine_history.py`：可重跑匯入器，預設處理 O-B0075-002 ZIP 與兩份既有 O-B0075-001 觀測快照；可以 `--zip`、重複指定 `--json`、`--station`、`--db` 覆寫參數。
- `tests/test_marine_history.py`：六項合成測試，涵蓋重複匯入、來源衝突與修訂稽核、缺值保留、帶時區的半開日期範圍、每日／每月統計、圓形平均、波向跨 0° 分箱及 SQL injection 防護。

執行新增測試：

```powershell
.\.venv\Scripts\python.exe -m unittest -v tests.test_marine_history
```

完整專案測試：

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -p 'test_*.py' -v
```

驗證結果：新增測試 **6/6 通過**；完整測試 **60/60 通過**。既有測試套件的一個離線 ZIP 測試會暫時寫入 `data/raw/marine/`，測試結束後已移除該次測試產生的唯一檔案；原始資料未變更。測試未呼叫 CWA 或 TDX API。

## 7. Git 忽略與授權紀錄

已在 `.gitignore` 加入：

```gitignore
data/raw/marine_history/*.zip
data/processed/marine_history/*.duckdb
data/processed/marine_history/*.duckdb.wal
```

以 `git check-ignore -v` 確認原始 O-B0075-002 ZIP 與 DuckDB 成果均被忽略，避免 42 MB 原始下載與本機衍生資料庫進入版本庫。程式、測試、requirements 與本報告保留為可追蹤專案成果。CWA 產品頁標示免費但有資料平台使用規範；本專題應保留資料來源與觀測時間資訊，對外再散布原始資料前依官方授權條款確認。[授權及取用說明](https://opendata.cwa.gov.tw/devManual/description)

## 8. 後續部署與資料更新規劃

1. 本地更新使用 `python scripts/import_marine_history.py`；產品優先序、來源時間、hash、批次、重複和差異都會留存。匯入程式只處理已存在檔案，沒有 API 或排程輪詢。
2. 未來如取得新 O-B0075-002 ZIP，先放入 raw archive（原檔唯讀保存），再以 `--zip` 指定新檔匯入。每次更新應保存不同的原始檔及 SHA-256，不覆寫既有原始資料。
3. 若部署在 Render 等 ephemeral filesystem 環境，需先配置 persistent disk 並把 DB 路徑指向掛載點。DuckDB 適合單機單寫入程序；多服務或多副本共同寫入時應另評估 PostgreSQL 等伺服器資料庫。
4. 本階段不接入 `app.py`，不新增 API 請求或自動更新工作；任何線上查詢整合、排程與雲端持久化應在研究者確認後另行處理。

## 9. 本階段成果清單

- DuckDB：`data/processed/marine_history/marine_history.duckdb`
- 匯入與查詢模組：`services/marine_history.py`
- 可重跑匯入程式：`scripts/import_marine_history.py`
- 測試：`tests/test_marine_history.py`
- 依賴固定：`requirements.txt` 增列 DuckDB 2.0.1
- Git 忽略：原始歷史 ZIP、本機 DuckDB 與 WAL
- 本報告：`reports/v40_history_database_validation.md`

未修改 `app.py`、原始資料或部署設定；未 commit、push 或部署。
