"""資料品質報告（Phase 1）

用法:
    python scripts/data_quality.py                       # 預設：全部已下載日期，品質評估用密集期
    python scripts/data_quality.py --eval-start 2026-09-01 --eval-end 2026-10-31

輸出:
    data/interim/daily_station_stats/YYYY-MM-DD.parquet   每站 × 日觀測統計（快取，已存在不重算）
    data/processed/tdx_daily_density.csv                  每日資料密度（dense／sparse）
    data/processed/station_quality.csv                    每站品質與排除原因（utf-8-sig）
    reports/data_quality.md                               報告
"""
import argparse
from pathlib import Path

import pandas as pd

from youbike.quality import (CITYWIDE_OUTAGE_SHARE, DOCK_CHANGE, MAX_GAP_MIN, MIN_IN_SERVICE, MIN_SLOT_COVERAGE,
                             MIN_VALID_DAY_SHARE, classify_days, daily_station_stats, station_quality)
from youbike.status import ROOT, TDX_DIR, load_stations, load_tdx

INTERIM = ROOT / "data" / "interim" / "daily_station_stats"


def build_daily(days: list[str]) -> pd.DataFrame:
    INTERIM.mkdir(parents=True, exist_ok=True)
    parts = []
    for d in days:
        f = INTERIM / f"{d}.parquet"
        if not f.exists() or f.stat().st_mtime < (TDX_DIR / f"{d}.parquet").stat().st_mtime:
            daily_station_stats(load_tdx(d, d), d).to_parquet(f, index=False)
        parts.append(pd.read_parquet(f))
    return pd.concat(parts, ignore_index=True)


def md_table(df: pd.DataFrame) -> str:
    cols = list(df.columns)
    lines = ["| " + " | ".join(map(str, cols)) + " |", "|" + " --- |" * len(cols)]
    for r in df.itertuples(index=False):
        lines.append("| " + " | ".join("" if pd.isna(v) else str(v) for v in r) + " |")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--eval-start", help="品質評估期間起（預設：第一個完整密集日）")
    ap.add_argument("--eval-end", help="品質評估期間迄（預設：最後一個密集日）")
    a = ap.parse_args()

    days = sorted(p.stem for p in TDX_DIR.glob("*.parquet"))
    daily = build_daily(days)
    dens = classify_days(daily)
    dens.to_csv(ROOT / "data/processed/tdx_daily_density.csv", index=False, encoding="utf-8-sig")

    dense_days = dens.loc[dens["density"] == "dense", "date"]
    # 預設評估期：密集日中「每站筆數正常」的期間（排除切換當天的半天資料）。
    # 用中位數當基準而不是最大值：單日若有重複或異常多的紀錄，用最大值會把其他日全部排除。
    dense_obs = dens.loc[dens["density"] == "dense", "obs_per_station"]
    full = dens[(dens["density"] == "dense") & (dens["obs_per_station"] >= 0.9 * dense_obs.median())]
    e0 = pd.Timestamp(a.eval_start).date() if a.eval_start else full["date"].min()
    e1 = pd.Timestamp(a.eval_end).date() if a.eval_end else full["date"].max()
    outage_dates = [d for d, o in zip(dens["date"], dens["citywide_outage"]) if o and e0 <= d <= e1]
    gap_dates = [d for d, g in zip(dens["date"], dens["citywide_gap"]) if g and e0 <= d <= e1]
    eval_dates = [d for d in dens["date"] if e0 <= d <= e1 and d not in outage_dates and d not in gap_dates]
    n_period = (pd.Timestamp(e1) - pd.Timestamp(e0)).days + 1
    missing_dates = sorted(set(pd.date_range(e0, e1).date) - set(eval_dates) - set(outage_dates) - set(gap_dates))

    stations = load_stations()
    q = station_quality(daily, stations, eval_dates)
    q.to_csv(ROOT / "data/processed/station_quality.csv", index=False, encoding="utf-8-sig")

    urban = q[q["urban"].fillna(False).astype(bool)]
    reason_counts = (urban.loc[urban["exclude"], "exclude_reason"].str.split("；").explode()
                     .str.replace(r"（.*", "", regex=True).value_counts())

    sparse = dens[dens["density"] == "sparse"]
    rep = f"""# 資料品質報告

由 `scripts/data_quality.py` 產生。資料：TDX 歷史車位（`data/tdx_history/parquet/`，已下載 {len(days)} 天：{days[0]} ～ {days[-1]}）。
營運時段一律看 06:00–24:00。

## 1. 資料密度：TDX 在 2026-08-31 前後格式不同

| 期間 | 天數 | 每日有資料站數（中位） | 每站每日筆數（中位） | 相鄰紀錄間隔中位（分） |
| --- | --- | --- | --- | --- |
| 稀疏（sparse） | {len(sparse)} | {sparse['stations'].median() if len(sparse) else '-'} | {sparse['obs_per_station'].median() if len(sparse) else '-'} | {sparse['median_gap_min'].median() if len(sparse) else '-'} |
| 密集（dense） | {len(dense_days)} | {dens.loc[dens['density']=='dense','stations'].median()} | {dens.loc[dens['density']=='dense','obs_per_station'].median()} | {dens.loc[dens['density']=='dense','median_gap_min'].median()} |

- 密集期：每站約每分鐘一筆。稀疏期：每站每天只有數十筆、間隔十幾到二十幾分，且每天約有 200–300 站完全沒紀錄。
- 稀疏期的 Σ|Δ可借| 只有密集期的約 40%（2025-11-01 vs 2026-10-01 比較），**流量類指標（淨流量、活動量下限、振幅）只用密集期**；稀疏期只用於見車率等狀態指標的長期趨勢，並註明解析度較粗。
- 每日密度明細：`data/processed/tdx_daily_density.csv`。

## 2. 評估期間

- 品質評估期間：**{e0} ～ {e1}**（{n_period} 天，納入評估 {len(eval_dates)} 天{'；缺 ' + '、'.join(map(str, missing_dates[:15])) + (' …' if len(missing_dates) > 15 else '') if missing_dates else ''}）。
- 全市停駛日（全市站日平均營運中比例 < {CITYWIDE_OUTAGE_SHARE:.0%}，整天不列入評估）：{'、'.join(map(str, outage_dates)) if outage_dates else '無'}。這類日子所有站都回報停止營運、可借＝可還＝0，指標計算（`metrics.py`）也會因「非營運中」而自動略過，平日／假日天數已扣除。
- 全市資料缺漏日（密集期中各站 5 分鐘格覆蓋率中位數 < {MIN_SLOT_COVERAGE:.0%}，即一般站都達不到有效日標準，整天不列入）：{'、'.join(map(str, gap_dates)) if gap_dates else '無'}。這是 TDX 整段沒有回傳資料，不是停駛；留著會漏掉缺漏時段（例如早上尖峰），使見車率偏高、活動量偏低。
- 有效日定義：當天 06:00–24:00 的 5 分鐘格有觀測比例 ≥ {MIN_SLOT_COVERAGE:.0%}，且最長無資料間隔 ≤ {MAX_GAP_MIN} 分。

## 3. 站點層級品質（原市區 8 區）

- 快照中原市區 8 區站數：{int(urban['in_snapshot'].sum())}（act=1：{int((urban['act'] == 1).sum())}）
- 評估期間 TDX 有資料：{int(urban['in_tdx'].sum())} 站
- **建議排除：{int(urban['exclude'].sum())} 站；可分析：{int((~urban['exclude']).sum())} 站**

排除原因（一站可多個原因）：

{md_table(reason_counts.rename_axis('原因').reset_index(name='站數'))}

排除門檻：有效天數比例 < {MIN_VALID_DAY_SHARE:.0%}、可借+可還 日最大值變動 ≥ {DOCK_CHANGE}、營運中觀測比例 < {MIN_IN_SERVICE:.0%}、TDX 或快照缺站。快照的 act 是 2026-11-19 當下狀態，只列在 note 欄當備註，不作為排除依據。

### 有效柱數與快照柱數的差

可借 + 可還（中位數）− 快照 tot：

{md_table(urban.loc[urban['in_tdx'] & urban['in_snapshot'], 'cap_vs_tot'].describe(percentiles=[.05, .25, .5, .75, .95]).round(1).rename_axis('統計').reset_index(name='值'))}

負值代表平常就有故障柱或故障車沒算進可借／可還；指標計算一律用 可借 + 可還 當有效柱數。

### 排除清單（原市區 8 區）

{md_table(urban.loc[urban['exclude'], ['station_id', 'name', 'sarea', 'tot', 'valid_days', 'exclude_reason', 'note']].sort_values(['sarea', 'station_id']).fillna({'valid_days': 0}).astype({'valid_days': int}))}

完整每站資料：`data/processed/station_quality.csv`。
"""
    (ROOT / "reports").mkdir(exist_ok=True)
    (ROOT / "reports/data_quality.md").write_text(rep, encoding="utf-8")
    print(rep[:3000])


if __name__ == "__main__":
    main()
