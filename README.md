# 台中市 YouBike 2.0 站點供需合理性與站點特性分析

用公開資料評估台中 YouBike 2.0 原市區 8 區（中、東、西、南、北、西屯、南屯、北屯）各站的柱數與配車是否合理，並分析站點的空間分布、一日節奏與區位關聯。
主要資料是 TDX 每分鐘車位資料（2026-09-01～11-30，平日 57 天、假日 29 天，可分析 886 站）。
方法參考臺北市資訊局 [taipei-doit/YouBike-Optimization](https://github.com/taipei-doit/YouBike-Optimization)，依台中的資料條件修改。

> **資料限制**：台中沒有公開逐筆借還交易，也沒有調度紀錄，只有每分鐘的可借、可還車數。
> 由車數變化推估的流量一律稱「淨流量」或「活動量下限」（同一分鐘一借一還會抵銷、分不出調度），**不是借車次數**。

![互動地圖操作示範](reports/readme/map-demo.gif)

上面是站點互動地圖的操作畫面：藍色是缺車站，點開看得到見車率、尖峰時段和建議，右上角切換圖層。下載 [`reports/map_stations.html`](reports/map_stations.html) 用瀏覽器打開就能用（底圖 © OpenStreetMap contributors）。

## 主要結果

- **缺車、不缺位**：平日見車率中位數 90.2%、見位率中位數 99.9%；缺位 0 站。
- **嚴重缺車 150 站**（見車率 < 85%），逐月、逐日、重抽檢查都穩定；門檻 90% 時缺車 427 站。
- **時段與區域**：平日 8 時最缺（84.7%）、17 時次之（86.2%）；北屯、西屯、南區占缺車站約七成。
- **閒置柱**：平日、假日都閒置的 9 站中，4 站可移撥共 54 柱（建議柱數 = 最多在站車數 + 2）。
- **服務缺口**：最近鄰站距離中位數 182 m，但距最近站超過 500 m 的人口約 5.6 萬人。
- **一日節奏**：KMeans（k = 4）分成住宅型兩種、學校型、就業型；嚴重缺車站 75% 是住宅型。
- **區位**：空間誤差模型中，見車率和里人口密度、300 m 內鄰站數負相關，和柱數正相關（相關，不是因果）。
- **季節代表性**：固定 743 站，9–11 月平均見車率 89.1%、近 12 個月 88.4%。

平日和假日每小時的見車率，8 時和 17 時是兩個低點：

![每小時見車率](reports/slides/figures/s09_hourly.png)

缺車站的位置，紅色是嚴重缺車：

![缺車站地圖](reports/slides/figures/s10_map.png)

離最近的站超過 500 m 的地方（紫色）：

![服務缺口地圖](reports/slides/figures/s12_gap_map.png)

四種站點一天的車輛進出：

![一日節奏分群](reports/slides/figures/s13_clusters.png)

詳細數字與表格在 `reports/*.md`；所有定義、門檻與程式位置在 [`docs/parameters.md`](docs/parameters.md)。

## 報告與簡報

| 檔案 | 內容 |
| --- | --- |
| [`reports/slides/taichung_youbike_slides.pptx`](reports/slides/taichung_youbike_slides.pptx) | 上台簡報（正文 18 張＋問答備用 9 張，含講者備註） |
| [`reports/preliminary_report.html`](reports/preliminary_report.html) | 互動報告（瀏覽器直接開） |
| [`reports/map_stations.html`](reports/map_stations.html) | 站點分類互動地圖 |
| [`reports/data_quality.md`](reports/data_quality.md) | 資料密度、評估期間、排除站清單 |
| [`reports/metrics_validation.md`](reports/metrics_validation.md) | 指標獨立重算核對 |
| [`reports/capture_ratio.md`](reports/capture_ratio.md) | 差分推估活動量 vs 官方月租借量 |
| [`reports/station_classification.md`](reports/station_classification.md)／[`.csv`](reports/station_classification.csv) | 缺車／缺位／兩頭缺／閒置柱分類、分級、敏感度、減柱建議 |
| [`reports/spatial_analysis.md`](reports/spatial_analysis.md) | 站距、服務涵蓋缺口 |
| [`reports/temporal_clusters.md`](reports/temporal_clusters.md) | 一日節奏分群與缺車分級交叉 |
| [`reports/location_analysis.md`](reports/location_analysis.md) | 區位關聯（空間誤差模型） |
| [`reports/sparse_trend.md`](reports/sparse_trend.md) | 近 12 個月季節背景與代表性 |
| `reports/figures/`、`reports/slides/figures/` | 報告用圖、簡報用圖 |

整個分析的流程：

![分析流程](reports/slides/figures/s04_pipeline.png)

## 環境

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pip install -e .            # 讓 scripts/ 能 import youbike
cp .env.example .env        # 填入自己的 TDX 金鑰
```

簡報檔用 Node.js 的 [pptxgenjs](https://github.com/gitbrent/PptxGenJS) 產生（`npm install -g pptxgenjs`）。

## 資料

`data/` 不放在 repo 裡，請自行下載到下列位置：

| 位置 | 資料 | 來源 |
| --- | --- | --- |
| `data/tdx_history/parquet/` | 台中公共自行車歷史車位（每分鐘） | [TDX 運輸資料流通服務](https://tdx.transportdata.tw)，用 `scripts/fetch_tdx_history.py` 下載（需免費會員金鑰） |
| `data/raw/youbike_realtime_*.json` | 台中 YouBike 2.0 站點與即時車位快照 | 政府資料開放平臺 136781；或 `scripts/collect_taichung_realtime.py` |
| `data/raw/mrt_green_line_stations.csv` | 臺中捷運綠線車站座標 | 政府資料開放平臺 144164 |
| `data/raw/mrt_station_ridership_202609.json` | 捷運各站旅運量（月） | 政府資料開放平臺 175718 |
| `data/raw/bus_stops.csv` | 市區公車站牌 | 政府資料開放平臺 81555 |
| `data/raw/village_population_11205.json`、`village_population_202609.json` | 各里人口、各區人口 | 政府資料開放平臺（臺中市人口統計） |
| `data/raw/village_boundary/` | 村里界圖（shapefile） | 內政部國土測繪中心 |
| `data/raw/gov_calendar_114.csv`、`gov_calendar_115.csv` | 政府行政機關辦公日曆 | 行政院人事行政總處 |
| `data/raw/bike_lanes/` | 臺中市主要自行車道 | 政府資料開放平臺 176033 |
| 月租借統計 | 臺中市公共自行車租賃情形（月） | 政府資料開放平臺 88614 |

## 執行

```bash
# 1. 下載 TDX 歷史車位（逐日轉 parquet，可中斷續抓；請勿高頻請求）
python scripts/fetch_tdx_history.py --start 2026-08-31 --end 2026-11-30   # 主分析（每分鐘資料）
python scripts/fetch_tdx_history.py --start 2025-11-01 --end 2026-08-30   # 季節背景（資料較稀疏）

# 2. 跑全部分析：品質 → 指標 → 核對 → 捕捉率 → 分類 → 空間 → 分群 → 區位 → 地圖 → 季節 → 簡報用圖
python scripts/run_pipeline.py
python scripts/run_pipeline.py --from classify_stations   # 從某一步開始

# 3. 產生簡報
NODE_PATH="$(npm root -g)" node scripts/build_slides.js
```

簡報封面的報告人寫在 `slides.local.json`（格式見 `slides.example.json`，不會上傳）；有這個檔時會另外產生含報告人的 `reports/slides/taichung_youbike_slides.local.pptx`。

## 結構

```
src/youbike/      共用程式：tdx、status、quality、metrics、calendar、classify、spatial、spatial_reg、clustering、plotstyle
scripts/          執行入口（run_pipeline.py 依序執行全部步驟；build_slides.js 產生簡報）
reports/          報告、圖表、互動地圖、簡報
docs/parameters.md  所有定義、參數、門檻與程式位置
```

## 參考

- 臺北市資訊局 [YouBike-Optimization](https://github.com/taipei-doit/YouBike-Optimization)（Apache License 2.0）：見車率、見位率、門檻 θ = 0.9、站點分類等做法。
- 資料依各平臺的開放授權條款使用（政府資料開放授權條款、TDX 服務條款）。
