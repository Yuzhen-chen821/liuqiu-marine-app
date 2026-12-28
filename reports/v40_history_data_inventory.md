# V4.0 小琉球歷史海象資料盤點與資料庫可行性

## 摘要

專題目前只有兩份 O-B0075-001 JSON 快照含小琉球浮標 46714D 的完整 48 小時觀測窗。每份各有 49 筆，時間範圍都是 2026-12-22 23:00 至 2026-12-24 23:00（`+08:00`）；兩份在 49 個測站／時間鍵上的完整觀測物件逐筆相同。合併原始數為 98，重疊重複 49，依 `(station_id, observed_at)` 去重後 49 筆。每個間隔均為 1 小時，沒有缺時。

中央氣象署另有每日更新、保留 30 天的 O-B0075-002，以及「資料浮標觀測歷史資料」TXT／CSV 下載介面，官方頁說明歷史資料自西元 2000 年起。這確認官方有更長期間資料的取得管道；但本次未登入下載，沒有證明 46714D 在該歷史介面的實際可選期間、長期取樣間隔或資料完整率。不能把上述兩天快照稱為長期歷史資料。

DuckDB 適合單機、單一服務程序的歷史查詢和時間序列彙整。既有 `.venv` 有 DuckDB 2.0.1，但 `requirements.txt` 沒有宣告它；本次未安裝套件、未建立資料庫檔，也未修改 `app.py` 或依賴。

## 1. 本機與課程資料盤點

### 專題目錄

檢查 `data/raw/marine/` 下的 JSON：

| 檔案 | 大小 | 46714D 觀測內容 |
|---|---:|---|
| `cwa_buoy_observation.json` | 1,769,464 bytes | 49 筆，2026-12-22 23:00 至 2026-12-24 23:00（UTC+08:00） |
| `20261224_235701/O-B0075-001.json` | 1,782,063 bytes | 49 筆，相同時間範圍 |
| `cwa_tide_forecast.json`、`20261225_142735/F-A0021-001.json` | 各為潮汐預報 | 沒有 46714D 觀測序列，不納入海象觀測統計 |

其他 `data/raw/marine/` 檔案是 TDX 長浪 ZIP，並非 O-B0075-001 浮標歷史觀測。專題沒有找到其他日期或長期 46714D JSON 快照。

### 課程目錄

以關鍵字 `O-B0075-001`、`46714D`、`小琉球浮標` 搜尋 `115-1_GISprog`、`gisprog-app-HW04`、`HW2`、`W10`、`week12`、`Week13`、`Week14` 與 `期中驗證`，在可搜尋的文字檔、Notebook 與程式資料中沒有找到其他小琉球浮標觀測快照。課程目錄裡的行政區 Shapefile 是 V3.2 海岸朝向代理的來源，不是海象時間序列；原始檔保持唯讀。

## 2. JSON 實際解析結果

讀取程式使用 Python 3.12.10、標準函式庫 `json`、`datetime`、`collections.Counter`，以 UTF-8／UTF-8 BOM 相容方式讀取；沒有改寫原始檔或呼叫 API。實際結構為：

```text
Records
└── SeaSurfaceObs
    └── Location[]
        ├── Station.StationID == "46714D"
        └── StationObsTimes.StationObsTime[]
            ├── DateTime
            └── WeatherElements
                ├── WaveHeight / WavePeriod / WaveDirection / SeaTemperature
                └── PrimaryAnemometer.WindSpeed / WindDirection
```

實際統計輸出：

```text
SNAPSHOT cwa_buoy_observation.json bytes 1769464 rows 49 duplicates 0
  start 2026-12-22T23:00:00+08:00 end 2026-12-24T23:00:00+08:00
SNAPSHOT 20261224_235701/O-B0075-001.json bytes 1782063 rows 49 duplicates 0
  start 2026-12-22T23:00:00+08:00 end 2026-12-24T23:00:00+08:00
AGGREGATE raw_rows 98 distinct_times 49 overlap_duplicates 49 conflicting_duplicate_values 0
same_timestamp_keys=True full_observation_objects_identical=True
interval_hours={1.0: 48} missing_hour_slots=0
```

重複鍵按測站代碼與含時區的 `DateTime` 判斷。兩檔 49 個時間鍵完全一致，完整 `StationObsTime` 物件也逐筆相同；因此這 49 筆是同一觀測序列的兩份快照副本，不是 98 筆不同歷史觀測。兩份檔案本身包含全資料集其他測站，**不得把 JSON 全檔大小當成小琉球單站資料大小**。

## 3. 欄位、單位與資料品質

CWA 氣象領域資料標準確認下列欄位語意及單位。實際 JSON 數值以字串形式出現，缺值以字串 `"None"` 表示；下表數量是兩份快照去重後的 49 個觀測時次。

| 欄位 | 單位／定義 | 非缺值筆數 | 缺值 | 實際範圍 |
|---|---|---:|---:|---:|
| `WaveHeight` | 浪高，m | 48 | 1 | 0.4–0.8 m |
| `WavePeriod` | 波浪週期，s | 48 | 1 | 4.3–7.2 s |
| `WaveDirection` | 波浪來向，度；真北 0／360°、東 90°、南 180°、西 270° | 48 | 1 | 146–191° |
| `PrimaryAnemometer.WindSpeed` | 風速，m/s | 43 | 6 | 1.4–6.6 m/s |
| `PrimaryAnemometer.WindDirection` | 風的來向，度 | 43 | 6 | 4–357° |
| `SeaTemperature` | 海溫，°C | 48 | 1 | 26.6–27.1°C |

此兩天快照中，上表六欄沒有 `-99`、`--`、空字串或無法轉數值的內容；缺值均為 `"None"`。其他結構還有 `WaveDirectionDescription`、`WindDirectionDescription`、`WindScale`、`MaximumWindSpeed`、`TideHeight`、`TideLevel`、`Temperature`、`StationPressure` 及 `SeaCurrents.Layer[]`。後續擴充欄位時應依正式資料標準另行保留單位與缺值定義，不能只從欄位名猜測。

檢查到的波高、週期及方向值均可解析，沒有負波高、負風速或超出方向角基本範圍的值。這只代表通過基本格式／數值範圍檢查，不代表 CWA 品質旗標已通過，也不足以判定物理異常；目前兩個 JSON 沒有另行納入品質旗標、儀器狀態或修訂版本資訊。風速、風向缺值比率為 6/49（12.2%）；其餘四欄各 1/49（2.0%）。

時間字串有明確 `+08:00` 偏移，適合解析成時區感知時間。49 筆涵蓋 48 小時並形成 48 個連續一小時差值；應用仍要以實際時間鍵檢查缺時，不能依序號假定完整。

## 4. 官方長期資料來源查核

| 來源 | 官方公開資訊 | 本次可確認範圍 | 仍待確認 |
|---|---|---|---|
| [O-B0075-001，48 小時浮標與潮位站海況監測](https://opendata.cwa.gov.tw/dataset/observation/O-B0075-001) | 更新頻率 4 次／小時；免費；依氣象資料開放平臺使用規範 | 現行短窗觀測來源；本機樣本的 46714D 列恰為逐時 49 筆 | `4/hr` 是產品更新頻率，不能直接推成每站每 15 分鐘都有一筆觀測 |
| [O-B0075-002，30 天浮標與潮位站海況監測](https://opendata.cwa.gov.tw/dataset/all/O-B0075-002) | 主要欄位含浪高、浪向、週期、海溫、風速、風向等；每日更新；免費；依 CWA 使用規範 | 官方提供約 30 天的滾動資料產品，適合近期回補與去重匯入 | 未以有效會員授權碼實際取回本次 46714D 回應；產品頁未承諾歷史逐時完整度，也未查到單一檔案固定大小 |
| [海象環境資訊平台：資料浮標觀測歷史資料](https://ocean.cwa.gov.tw/V2/data_interface/datasets) | 官方描述為西元 2000 年起的 CWA 海氣象浮標／波浪站／浮球實測資料；可下載 TXT、CSV；平台稱資料免費，會員可下載更多資料 | 確認有較長期歷史資料下載介面及 TXT／CSV 形式，不是預報資料 | 未以互動表單選取 46714D 並下載檔案，故不宣稱該站自 2000 年起每小時連續可取；需實測站點、起訖日期、欄位與檔案大小 |
| [CWA 短期過去資料 API 使用說明](https://opendata.cwa.gov.tw/devManual/description) | 會員授權碼可查支援的資料代碼、資料 metadata、可用檔案清單與下載 URL；查詢含 `timeFrom`／`timeTo` 等選項 | 有正式 API 流程可查短期過去資料供應範圍及下載網址 | 未呼叫需要授權的端點；未確認 O-B0075-002 是否列入該 API 可下載清單及其可回溯期限 |

目前最有把握的設計是先以 O-B0075-002 每日取得 30 天重疊窗作近期回補，將每列依主鍵冪等匯入；再以官方歷史下載介面或 HistoryAPI 取得較早資料做一次性／按需回填。實作前需由使用者或授權環境確認 `46714D` 的可選資料時間範圍、長期檔案時間間隔、CWA HistoryAPI 對該資料代碼的支援狀態及資料使用限制。這次沒有向任何 CWA API 發出請求，也沒有保存新原始檔。

官方標準：[WaveHeight／WavePeriod／WaveDirection](https://opendata.cwa.gov.tw/opendatadoc/insrtuction/CWA_Data_Standard.pdf#page=55)、[SeaTemperature](https://opendata.cwa.gov.tw/opendatadoc/insrtuction/CWA_Data_Standard.pdf#page=53)、[WindSpeed／WindDirection](https://opendata.cwa.gov.tw/opendatadoc/insrtuction/CWA_Data_Standard.pdf#page=42)。CWA 產品授權頁：[氣象資料開放平臺使用規範](https://opendata.cwa.gov.tw/about/rules)。

## 5. DuckDB 可行性與建議 Schema

專題 `.venv` 的實際套件盤點結果為 Python 3.12.10、DuckDB 2.0.1；現行 `requirements.txt` 只有 Solara、Leafmap、ipyleaflet 三項，沒有 DuckDB。沒有執行安裝，也沒有修改依賴檔。若 V4.0 實作決定採用 DuckDB，應把經相容性測試的版本明確加入 `requirements.txt`，不能依賴本機未宣告套件。

### 核心觀測表

```sql
CREATE TABLE marine_observations (
    station_id VARCHAR NOT NULL,
    observed_at TIMESTAMPTZ NOT NULL,
    wave_height_m DOUBLE,
    wave_period_s DOUBLE,
    wave_direction_deg DOUBLE,
    wave_direction_text VARCHAR,
    wind_speed_ms DOUBLE,
    wind_direction_deg DOUBLE,
    wind_direction_text VARCHAR,
    sea_temperature_c DOUBLE,
    air_temperature_c DOUBLE,
    pressure_hpa DOUBLE,
    tide_height_m DOUBLE,
    source_dataset_id VARCHAR NOT NULL,
    first_ingested_at TIMESTAMPTZ NOT NULL,
    last_seen_at TIMESTAMPTZ NOT NULL,
    current_record_hash VARCHAR NOT NULL,
    PRIMARY KEY (station_id, observed_at)
);
```

`observed_at` 用保留時區的時間型別，輸入可先轉成 UTC 作同一瞬間比對，查詢顯示再轉 Asia/Taipei。所有觀測欄位保留 nullable；不得把 `None`／其他官方缺值標記填成 0。原始 JSON 沒出現的單位或資料欄位，不推定補齊。

另建兩張輔助表：

| 表 | 建議欄位 | 用途 |
|---|---|---|
| `observation_ingest_runs` | `batch_id`、`dataset_id`、`retrieved_at`、檔案／回應 SHA-256、起訖觀測時間、原始列數、唯一列數、新增／重複／修訂／衝突筆數、狀態與錯誤摘要 | 可追查每次匯入結果，不保存 Token 或 API Key |
| `observation_revisions` | `station_id`、`observed_at`、`source_dataset_id`、`record_hash`、`captured_at`、規格化觀測值或安全 JSON payload | 同一主鍵資料若來源日後修訂，留存版本並明確記錄，不靜默抹去舊值 |

海流是巢狀的 `SeaCurrents.Layer[]`，若未來納入，宜另建以 `(station_id, observed_at, layer_number)` 為鍵的 `marine_current_layers` 子表，不把陣列文字塞入數值欄位。

### 去重與資料修訂

1. 每次擷取先寫入暫存表並正規化時間、數值及缺值；記錄來源產品、擷取時間及整列 hash。
2. 以 `(station_id, observed_at)` 作觀測唯一鍵。同鍵且 hash 相同時記為重複匯入，不新增觀測列。
3. 同鍵但值不同時，先將新舊版本及來源寫入 `observation_revisions`，並標記資料修訂／來源差異；依事先核定的來源優先規則更新主表，不能用「最後下載檔」無條件覆寫。
4. O-B0075-001 與 O-B0075-002 的重疊時段可能包含同一時間鍵；同時保留兩者來源 provenance。V4.0 匯入前應用實際 46714D 回應量化兩產品重疊值差異，再定來源優先規則。

## 6. 容量、部署、多使用者及更新分工

### 容量估算

現有資料只有 49 個唯一小琉球觀測時次，無法實測長期 DuckDB 檔案增長。若某站長期每小時一筆，約 8,760 rows／年；只存 6 個主要數值欄位、時間、站碼及少量來源欄位，未壓縮數值量級約每年 1 MB 內，含 DuckDB metadata、來源及修訂紀錄仍預期是每站每年數 MB 級。這是 schema 容量估算，不是實測檔案大小；取得數月真實資料後需再量測並包含原始匯入批次及修訂表。

### Render 與查詢併發

- Render 一般服務檔案系統是 ephemeral；要保留部署／重啟後的 `.duckdb`，須放在 persistent disk mount path。只有 mount path 內檔案會持續保存。
- Render persistent disk 僅供一個 service instance 使用，不能掛載給其他 service，也不能對有 disk 的服務水平擴成多個 instances；部署替換會有短暫停機。這使「同一 Render Disk 上由 Web 服務與獨立 Cron Job 共用 DuckDB」不可直接採用。
- DuckDB 官方併發文件說明：read-write 模式由單一程序讀寫，程序內可有多個 reader/writer threads；多程序可同時 read-only，但不允許多程序同時寫同一原生 DB。初期可用一個 Solara instance、單一寫入者與批次交易，多使用者查詢採唯讀／程序內協調。
- 若未來需要多個 Render instances 或 Web／排程服務各自執行，改用具伺服器端併發能力的資料庫（例如 PostgreSQL），或把 DuckDB 用於離線分析而將線上寫入放到共享服務；不要把本機 `.duckdb` 放在多副本間共享的檔案系統。

### 建議更新分工

- 現有 `services/marine_api.py` 900 秒記憶體快取只供 V2/V3 即時摘要使用。它不保存歷史，也不應在使用者查詢、切換頁籤或切換景點時寫入資料庫。
- 未來獨立匯入程序以 O-B0075-002 每日回補 30 日重疊窗，按唯一鍵冪等匯入；另以官方歷史平台／支援的 HistoryAPI 一次性回填舊年資料。是否再以 48 小時 O-B0075-001 增加更短延遲的增量，需先確認配額、排程成本及兩產品同時次的修訂差異。
- Web 查詢僅讀取 DuckDB 已匯入資料，按 station/time range 聚合並回傳圖表資料；更新工作失敗時保留舊資料並顯示資料最後匯入時間。前端不能直接觸發全站重新下載。
- 官方目錄資料頁沒有公開本次查得的每金鑰日／月 API 額度數值；排程頻率與批次大小需在實作前確認會員／資料服務 quota，不能依產品更新頻率猜測額度。

## 7. 本階段未做的工作

- 沒有下載 O-B0075-002、歷史平台 TXT／CSV 或 HistoryAPI 檔案；沒有 API 呼叫或使用憑證。
- 沒有創建 DuckDB `.duckdb` 檔、安裝套件、修改 `requirements.txt`、`app.py` 或新增背景輪詢。
- 尚未核實 46714D 在 2000 年起歷史下載介面的實際起始年份、逐時連續性、品質旗標、補值／修訂慣例、單檔大小與完整 API quota。
- V4.0 的時間範圍選擇、圖表型態、歷史更新頻率與部署持久化方案需在上述資料試下載與套件相容性驗證後再定。

## 來源

- [CWA O-B0075-001：48 小時浮標／潮位站監測資料](https://opendata.cwa.gov.tw/dataset/observation/O-B0075-001)
- [CWA O-B0075-002：30 天浮標／潮位站監測資料](https://opendata.cwa.gov.tw/dataset/all/O-B0075-002)
- [CWA API Swagger](https://opendata.cwa.gov.tw/dist/opendata-swagger.html)
- [CWA 短期過去資料 API 使用說明](https://opendata.cwa.gov.tw/devManual/description)
- [CWA 海象資料下載平台與浮標歷史資料目錄](https://ocean.cwa.gov.tw/V2/data_interface/datasets)
- [CWA 氣象資料開放平臺使用規範](https://opendata.cwa.gov.tw/about/rules)
- [CWA 氣象領域資料標準 PDF](https://opendata.cwa.gov.tw/opendatadoc/insrtuction/CWA_Data_Standard.pdf)
- [DuckDB concurrency](https://duckdb.org/docs/current/connect/concurrency)
- [Render persistent disks](https://render.com/docs/disks)
