"""差分法捕捉率（Phase 2）：全市活動量下限 vs 官方月租借車次。

每一次租借 = 借出一輛（可借 −1）＋ 歸還一輛（可借 +1），若每個變化都被捕捉，Σ|Δ可借| ≈ 2 × 租借車次。
捕捉率 = 活動量 ÷ (2 × 租借車次)。< 1 代表兩次更新間的一借一還互相抵銷等造成的低估；
抖動（±1 來回）與調度會讓它偏高。基準版用全部 Δ（含調度，公開資料分不出來）。

用法: python scripts/capture_ratio.py [--month 2026-09]
輸出: data/interim/metrics_city/YYYY-MM-DD.parquet（全市每站每日，快取）、reports/capture_ratio.md
"""
import argparse

import pandas as pd

from youbike.metrics import day_metrics
from youbike.status import ROOT, TDX_DIR, load_stations, load_tdx

CACHE = ROOT / "data" / "interim" / "metrics_city"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--month", default="2026-09")
    a = ap.parse_args()
    CACHE.mkdir(parents=True, exist_ok=True)
    days = [d.date().isoformat() for d in pd.date_range(f"{a.month}-01", pd.Period(a.month).end_time.date())]
    missing = [d for d in days if not (TDX_DIR / f"{d}.parquet").exists()]
    if missing:
        raise SystemExit(f"TDX 缺 {len(missing)} 天：{missing[:5]}…，先下載完整月份")
    parts = []
    for d in days:
        f = CACHE / f"{d}.parquet"
        if not f.exists():
            _, daily = day_metrics(load_tdx(d, d), d)
            daily.to_parquet(f, index=False)
            print(d, len(daily), "站", flush=True)
        parts.append(pd.read_parquet(f))
    city = pd.concat(parts, ignore_index=True)

    monthly = pd.read_csv(ROOT / "data/processed/monthly_rental_stats.csv", encoding="utf-8-sig")
    monthly.columns = [c.replace("﻿", "") for c in monthly.columns]
    rentals = int(monthly.loc[monthly["年月"] == a.month, "租借車次"].iloc[0])

    st = load_stations().set_index("station_id")
    city["urban"] = city["station_id"].map(st["urban"]).fillna(False)
    tot = city[["activity", "activity_nf", "activity_nojump", "activity_run"]].sum()
    rows = [
        ("基準：全部 Σ|Δ|（含調度）", tot["activity"]),
        ("扣除大跳動（單分鐘 |Δ| ≥ 5）", tot["activity_nojump"]),
        ("扣除抖動（±1 兩分鐘內來回）", tot["activity_nf"]),
        ("扣除大跳動＋連續同向段（10 分內同向 ≥ 10）", tot["activity_run"]),
    ]
    tab = pd.DataFrame([{"版本": n, "全市活動量（月）": f"{v:,.0f}", "捕捉率": f"{v / (2 * rentals):.1%}"} for n, v in rows])
    urban_share = city.loc[city["urban"], "activity"].sum() / tot["activity"]
    n_days = city["date"].nunique()

    md = f"""# 差分法捕捉率（{a.month}）

由 `scripts/capture_ratio.py` 產生。官方租借車次（data.gov.tw 88614）：**{rentals:,}**（{n_days} 天，日均 {rentals / n_days:,.0f}）。
TDX 全市 {city['station_id'].nunique()} 站、每分鐘資料、06:00–24:00。

捕捉率 = 全市活動量 ÷（2 × 租借車次）。

| 版本 | 全市活動量（月） | 捕捉率 |
| --- | --- | --- |
""" + "\n".join(f"| {r.版本} | {r._2} | {r.捕捉率} |" for r in tab.itertuples()) + f"""

- 原市區 8 區占全市活動量（基準版）{urban_share:.1%}。
- 只看 06:00–24:00，凌晨 00:00–06:00 的借還沒算進來，捕捉率因此略被低估。
- 捕捉率 < 100% 的主因是同一分鐘內一借一還互相抵銷；> 100% 則代表抖動或調度被當成使用。
- 基準版包含調度車的搬運量（公開資料分不出來）。大跳動（單分鐘 |Δ| ≥ 5）只占很小比例，扣不扣捕捉率差不到 2 個百分點。
  解讀報告中的「活動量」時，應把它當成**與租借量同數量級、但不等於借車次數**的指標，用於站間比較而不是絕對量。
"""
    (ROOT / "reports/capture_ratio.md").write_text(md, encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
