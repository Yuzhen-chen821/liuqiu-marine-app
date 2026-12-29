# V5.4.1 跨平台部署輸入 SHA-256 驗證

狀態：修正已完成，等待本機驗收；未 commit、push 或重新部署。Docker CLI 不可用，所以這份報告的「checkout 建置」是以暫存目錄逐一寫入 Git index blob 位元組，並用專題 Python 執行既有 builder；不是 Docker image build，也不是 Linux container 執行。

## 實際根因

Windows Git 全域設定 `core.autocrlf=true`。V5.4.0 沒有對部署輸入設定 `.gitattributes`：兩個 JSON manifest 在 Windows 工作樹為 CRLF，但 Git index／commit blob 正規化為 LF；CSV 工作樹及 blob 都為 LF。外層 manifest 的 `source_manifest_sha256` 是依 Windows CRLF 子 manifest 計算，Linux checkout 取到 LF blob 後雜湊不同，builder 依原有完整性閘門正確以 exit code 2 停止。

V5.4.0 實際位元組與 SHA-256：

| 檔案 | Windows 工作樹 | V5.4.0 commit blob（LF） | 結果 |
|---|---:|---:|---|
| `marine_history.csv` | 1,106,224 bytes；`542a7fb525043d101d5e9fa92971397dd4022dfea1b59bec56a9442db3df2187` | 1,106,224 bytes；`542a7fb525043d101d5e9fa92971397dd4022dfea1b59bec56a9442db3df2187` | 相同 |
| `marine_history_manifest.json` | 571 bytes；`fccdf62516d2410fdf5650b4377a075c87afad5951eee0b26a135d6e208c88b1` | 554 bytes；`6af749776b99840a67e21aadf93ebe9437a06c93b1245b77cd4e67d88abe7d4f` | 不同 |
| `deployment_manifest.json` | 1,749 bytes；`6c4843720bce9844cc7fb3970099b6beaa5bde6314ad5292760be9a360fa8713` | 1,721 bytes；`22d2964d57f7aee4238f69481a6ac6098f5ec7a2cd798e4d80045dc1a0fd9e81` | 不同 |

外層 manifest 寫入的來源 manifest hash 是 Windows 工作樹值 `fccdf...`；模擬 checkout 的來源 manifest 實際值為 `6af749...`。對 commit blob 位元組執行 builder，實際 exit code 為 **2**，錯誤為「歷史資料或來源 manifest SHA-256 不一致」。失敗由 hash 驗證阻擋，沒有寫出 DuckDB。

## 修正與最後位元組

新增 `.gitattributes`，針對三個部署輸入明確設定 `-text`，禁止 `core.autocrlf` 對這些檔案轉換位元組。兩個 JSON manifest 正規化為 LF；沒有變更授權欄位、觀測列、觀測值或時間。CSV 位元組完全未改。依 CSV → 來源 manifest → 外層 manifest 的順序核對／寫入 hash：

| 最終檔案 | bytes | 最終 SHA-256 | 核對關係 |
|---|---:|---|---|
| `marine_history.csv` | 1,106,224 | `542a7fb525043d101d5e9fa92971397dd4022dfea1b59bec56a9442db3df2187` | 子 manifest 與外層 manifest 的 CSV hash 均相同 |
| `marine_history_manifest.json` | 554 | `6af749776b99840a67e21aadf93ebe9437a06c93b1245b77cd4e67d88abe7d4f` | 外層 `source_manifest_sha256` 相同 |
| `deployment_manifest.json` | 1,721 | `aba17399c5ae35a33ec4951a038984c25af8a3e1bed407998fe8c176a4a968b8` | 外層 manifest 審計 hash；它不是自我引用欄位 |

`git check-attr` 對三個檔案回報 `text: unset`（即 `-text` 規則），`git ls-files --eol` 在暫存後三檔均為 `i/lf w/lf attr/-text`。因此 Windows 和 Linux checkout 都保留提交中的原始位元組，hash 不依賴工作站換行設定。

新增回歸測試：將測試用核准 LF manifest 模擬轉成 CRLF，`validate_bundle` 必須拒絕且不建輸出；還原 LF 後，既有 builder 成功。測試保留 fail-closed 行為，不做換行正規化、不跳過 hash 或授權檢查。

## 暫存 index checkout 建置結果

由 V5.4.0 HEAD tree 加上 V5.4.1 暫存 index blobs，在系統暫存目錄重建 checkout；部署檔案的 SHA-256 與上表最終值逐一相同。以既有 `scripts/build_deployment_snapshots.py --optional` 建置：

```text
SIM_BUILD_EXIT=0
HISTORY_DB_CREATED=True station=46714D rows=721 valid_wave_direction=717 csv_sha256=542a7fb525043d101d5e9fa92971397dd4022dfea1b59bec56a9442db3df2187
DEPLOYMENT_SNAPSHOTS=BUILT; CWA/TDX API calls=0; snapshot_files=0; history_rows=721; valid_wave_direction=717
DB_BYTES=1060864
ROWS=721 UNIQUE=721 VALID_DIRECTION=717 MISSING_DIRECTION=4
MIN=2026-11-27 23:00:00+08:00 MAX=2026-12-27 23:00:00+08:00
V42_ANALYSIS_EQUAL=True
```

以原始資料庫及新建暫存 DuckDB 比較 50、100、200 m 全期間分析，三尺度六景點的結果完全一致。CSV hash 未變，因此原本 721 列的觀測欄位、時間與缺值標記均未改。

完整單元測試 `python -m unittest discover -s tests -p 'test_*.py' -v`：**107 tests passed**，其中新增 CRLF 轉換回歸測試通過。`compileall`、`import app`、`pip check` 及 `git diff --cached --check` 也都通過。

## Docker 與剩餘限制

`.gitattributes` 保證 Git checkout 位元組一致；暫存 index checkout 已實際通過 Python builder。此環境找不到 Docker CLI，**未實際建置 image、啟動 container 或部署 Render**。這些項目仍待驗收；本次沒有修改 Dockerfile、API、快取、UI、地圖或分析算法，也沒有 commit、push 或重新部署。
