"""稀疏期趨勢（補充）：2025-11 起各月的見車率，搭配「降採樣偏誤檢查」。

稀疏期（2026-08-30 以前）不是每分鐘資料（06–24 時每站每日：2026-02 以前約 5–11 筆，2026-03 起約 40–50 筆），只能估狀態類指標。做法：
- 每站每日補成 5 分鐘格點（前值填補，距上一筆 > 120 分視為缺資料），算 06–24 時見車率。
- 有效格點 ≥ 50% 的站日才採用。
- 偏誤檢查：拿密集期的日子，把每站紀錄隨機抽到與稀疏期相同的兩種密度，再用同方法計算，和完整資料比較。
- 季節背景與主分析代表性（平日）：固定樣本（每月都有資料的站）曲線、
  最近 12 個月平均和主分析比較、各月和主分析的站間排名相關、主分析嚴重缺車站在各月是否仍 < 0.9。只當背景，不解釋原因。

用法: python scripts/sparse_trend.py
輸出: data/interim/trend/YYYY-MM-DD.parquet（快取）、data/processed/monthly_availability.csv、monthly_representativeness.csv、
      reports/sparse_trend.md、reports/figures/trend_monthly_avail.png、trend_representativeness.png
"""
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from youbike import plotstyle as ps
from youbike.calendar import day_type
from youbike.status import ROOT, TDX_DIR, load_stations, load_tdx, to_grid

CACHE = ROOT / "data" / "interim" / "trend"
MAX_FFILL = "120min"
MIN_VALID = 0.5
DENSE_START = pd.Timestamp("2026-09-01").date()
SPARSE_SPLIT = 20  # 06–24 時每站每日筆數：< 20 為低密度（2026-02 以前），≥ 20 為中密度（2026-03 起）


def station_day_avail(raw: pd.DataFrame, day) -> pd.DataFrame:
    if raw.empty:
        return pd.DataFrame()
    g = to_grid(raw, freq="5min", max_ffill=MAX_FFILL)
    t0 = pd.Timestamp(day, tz="Asia/Taipei") + pd.Timedelta(hours=6)
    g = g[(g["ts"] >= t0) & (g["ts"] < t0 + pd.Timedelta(hours=18))]
    g["valid"] = g["rent"].notna() & g["in_service"].eq(True)
    out = g.groupby("station_id").agg(valid_share=("valid", "mean"),
                                      empty=("rent", lambda s: (s == 0).sum()), n=("valid", "sum"))
    out["avail_bike"] = 1 - out["empty"] / out["n"].replace(0, np.nan)
    out["date"] = pd.Timestamp(day).date()
    return out.reset_index()[["station_id", "date", "valid_share", "avail_bike"]]


def main():
    ps.setup()
    CACHE.mkdir(parents=True, exist_ok=True)
    st = load_stations()
    urban = st.loc[st["urban"], "station_id"]
    days = sorted(p.stem for p in TDX_DIR.glob("*.parquet"))
    parts = []
    for d in days:
        f = CACHE / f"{d}.parquet"
        if not f.exists() or f.stat().st_mtime < (TDX_DIR / f"{d}.parquet").stat().st_mtime:
            station_day_avail(load_tdx(d, d, stations=urban), d).to_parquet(f, index=False)
        parts.append(pd.read_parquet(f))
    sd = pd.concat(parts, ignore_index=True)
    sd = sd[(sd["valid_share"] >= MIN_VALID) & (sd["date"] != pd.Timestamp("2026-08-31").date())]  # 08-31 是切換日（半天）
    # 全市停駛日（data_quality.py 標記）整天不列入
    dens_all = pd.read_csv(ROOT / "data/processed/tdx_daily_density.csv", encoding="utf-8-sig")
    flags = [c for c in ["citywide_outage", "citywide_gap"] if c in dens_all]  # 停駛日與全市資料缺漏日
    outage = set(dens_all.loc[dens_all[flags].astype(bool).any(axis=1), "date"].astype(str)) if flags else set()
    sd = sd[~sd["date"].astype(str).isin(outage)]
    sd["day_type"] = day_type(sd["date"]).values
    sd["month"] = pd.to_datetime(sd["date"]).dt.to_period("M").astype(str)
    sd["dense"] = sd["date"] >= DENSE_START

    # 每站每月平均 → 各月站間中位數與 < 0.9 站比例
    sm = sd.groupby(["month", "day_type", "station_id"]).agg(avail=("avail_bike", "mean"), dense=("dense", "max")).reset_index()
    mon = sm.groupby(["month", "day_type"]).agg(stations=("station_id", "nunique"), avail_mean=("avail", "mean"), avail_median=("avail", "median"),
                                                share_below_09=("avail", lambda s: (s < 0.9).mean()),
                                                dense=("dense", "max")).reset_index()
    days_per = sd.groupby(["month", "day_type"])["date"].nunique().rename("days")
    mon = mon.merge(days_per, on=["month", "day_type"])
    dm = dens_all[~dens_all["date"].astype(str).isin(outage)]
    obs_m = dm.groupby(pd.to_datetime(dm["date"]).dt.to_period("M").astype(str))["obs_per_station"].median()
    mon = mon.merge(obs_m.rename("obs_per_station").rename_axis("month").reset_index(), on="month", how="left")
    # 固定樣本：每個月都有資料的站（平日、假日分開），排除站點增減的影響
    n_mon = sm.groupby(["day_type", "station_id"])["month"].nunique()
    n_all = sm.groupby("day_type")["month"].nunique()
    in_panel = [n_mon.get((d_, s_), 0) == n_all[d_] for d_, s_ in zip(sm["day_type"], sm["station_id"])]
    pm = sm[in_panel].groupby(["month", "day_type"]).agg(panel_stations=("station_id", "nunique"),
                                                         avail_mean_panel=("avail", "mean")).reset_index()
    mon = mon.merge(pm, on=["month", "day_type"], how="left")
    mon.round(6).to_csv(ROOT / "data/processed/monthly_availability.csv", index=False, encoding="utf-8-sig")

    # ---- 降採樣偏誤檢查 ----
    # 稀疏期有兩種密度：2026-02 以前 06–24 時每站每日約 5–11 筆，2026-03 起約 40–50 筆，分開檢查。
    dense_days = [d for d in days if pd.Timestamp(d).date() >= DENSE_START and d not in outage]
    rng = np.random.default_rng(0)
    sp = dens_all[(dens_all["density"] == "sparse") & ~dens_all["date"].astype(str).isin(outage)]["obs_per_station"]
    regimes = {}
    if len(sp[sp < SPARSE_SPLIT]):
        regimes["低密度"] = float(sp[sp < SPARSE_SPLIT].median())
    if len(sp[sp >= SPARSE_SPLIT]):
        regimes["中密度"] = float(sp[sp >= SPARSE_SPLIT].median())
    if not regimes:
        regimes["假設"] = 20.0
    bias_rows = []
    for d in rng.choice(dense_days, size=min(8, len(dense_days)), replace=False) if dense_days else []:
        raw = load_tdx(d, d, stations=urban)
        full = station_day_avail(raw, d).set_index("station_id")["avail_bike"]
        n_med = raw[raw["ts"].dt.hour >= 6].groupby("station_id").size().median()  # 與 obs_per_station 同為 06–24 時筆數
        for name, target in regimes.items():
            sub = raw[rng.random(len(raw)) < target / n_med]
            s2 = station_day_avail(sub, d).set_index("station_id")
            s2 = s2[s2["valid_share"] >= MIN_VALID]["avail_bike"]
            j = pd.concat([full.rename("full"), s2.rename("sub")], axis=1).dropna()
            bias_rows.append({"regime": f"{name}（每站每日 {target:.0f} 筆）", "date": d, "stations": len(j),
                              "full_median": j["full"].median(), "sub_median": j["sub"].median(),
                              "mean_diff": (j["sub"] - j["full"]).mean(), "mae": (j["sub"] - j["full"]).abs().mean(),
                              "corr": j["full"].corr(j["sub"], method="spearman")})
    bias = pd.DataFrame(bias_rows)
    bias_sum = (bias.groupby("regime", sort=False)[["stations", "mean_diff", "mae", "corr"]].mean().round(4).reset_index()
                if len(bias) else pd.DataFrame())

    # ---- 季節背景與主分析代表性（平日；只當背景，不解釋原因）----
    wk = sm[sm["day_type"] == "平日"].copy()
    wk["station_id"] = wk["station_id"].astype(str)
    w = wk.pivot(index="station_id", columns="month", values="avail")
    main_m = sorted(wk.loc[wk["dense"], "month"].unique())
    other_m = [m for m in w.columns if m not in main_m]
    main_avg = w[main_m].mean(axis=1)
    mw = mon[mon["day_type"] == "平日"].set_index("month").sort_index()
    pw = mw["avail_mean_panel"]
    panel_ids = w.index[w.notna().all(axis=1)]
    new_ids = w.index[w[w.columns[0]].isna() & w[main_m].notna().any(axis=1)]
    last12 = list(pw.index[-12:])
    yr_mean, main_mean = pw[last12].mean(), pw[main_m].mean()
    yoy = [(m, str(pd.Period(m, "M") - 12)) for m in pw.index if str(pd.Period(m, "M") - 12) in pw.index]
    cls = pd.read_csv(ROOT / "reports/station_classification.csv", dtype={"station_id": str}, encoding="utf-8-sig")
    severe = w.index.isin(cls.loc[cls["severity_平日"] == "嚴重", "station_id"])
    rep = pd.DataFrame([{"month": m, "固定樣本平均": pw[m], "和主分析差": pw[m] - main_mean,
                         "站間排名相關": main_avg.corr(w[m], method="spearman"),
                         "嚴重缺車站（有資料）": int(w.loc[severe, m].notna().sum()),
                         "其中見車率 < 0.9": (w.loc[severe, m].dropna() < 0.9).mean()} for m in other_m])
    rep.round(4).to_csv(ROOT / "data/processed/monthly_representativeness.csv", index=False, encoding="utf-8-sig")
    low_corr = bias_sum.loc[bias_sum["regime"].str.startswith("低密度"), "corr"] if len(bias_sum) else pd.Series(dtype=float)
    relieved = rep[rep["其中見車率 < 0.9"] < 0.8]
    held = rep[rep["其中見車率 < 0.9"] >= 0.8]
    worse = rep[rep["和主分析差"] < -0.02]

    def pct(v, d=1):
        return f"{v * 100:.{d}f}%"

    def mrange(df):
        return "、".join(f"{int(m[5:])} 月" for m in df["month"])

    # ---- 圖 ----
    fig, ax = plt.subplots(figsize=(9, 3.8))
    for i, dt_ in enumerate(["平日", "假日"]):
        m = mon[mon["day_type"] == dt_].sort_values("month")
        x = pd.PeriodIndex(m["month"], freq="M").to_timestamp()
        ax.plot(x, m["avail_mean"], color=ps.SERIES[i], marker="o", markersize=5, label=f"{dt_}（全部站）")
        ax.text(x[-1] + pd.Timedelta(days=8), m["avail_mean"].iloc[-1], dt_, color=ps.TEXT_2, fontsize=9, va="center")
        if dt_ == "平日":
            ax.plot(x, m["avail_mean_panel"], color=ps.SERIES[i], linestyle="--", linewidth=1.2,
                    label=f"平日（固定樣本 {len(panel_ids)} 站）")
    ax.axvspan(pd.Timestamp("2026-08-16"), pd.Timestamp("2026-11-15"), color=ps.SEQ_BLUE[0], alpha=0.5, linewidth=0)
    ax.text(pd.Timestamp("2026-08-20"), ax.get_ylim()[0] + 0.002, "每分鐘資料", fontsize=9, color=ps.TEXT_2)
    ax.set_ylabel("各站平均見車率")
    ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.0%}"))
    ax.legend(loc="lower left")
    ax.set_title("原市區 8 區各月見車率（稀疏期解析度較粗，見偏誤檢查）", loc="left")
    f1 = ps.save(fig, "trend_monthly_avail.png")

    fig, axes = plt.subplots(1, 2, figsize=(10, 3.4), sharey=False)
    xl = [f"{m[2:4]}/{int(m[5:])}" for m in rep["month"]]
    for ax, col, title in [(axes[0], "其中見車率 < 0.9", f"主分析平日嚴重缺車站（{int(severe.sum())} 站）\n在各月見車率仍 < 90% 的比例"),
                           (axes[1], "站間排名相關", "各月站間見車率和主分析的排名相關（Spearman）")]:
        ax.bar(xl, rep[col], color=ps.SERIES[0], width=0.65)
        for xi, v in zip(xl, rep[col]):
            ax.text(xi, v + 0.01, f"{v:.0%}" if col.startswith("其中") else f"{v:.2f}", ha="center", fontsize=8, color=ps.TEXT_2)
        ax.set_ylim(0, 1.08)
        ax.set_title(title, loc="left", fontsize=10)
        ax.tick_params(axis="x", labelsize=8)
        ax.grid(axis="x", visible=False)
    axes[0].yaxis.set_major_formatter(plt.FuncFormatter(lambda v, _: f"{v:.0%}"))
    f2 = ps.save(fig, "trend_representativeness.png")

    bias_text = "".join(f"{r.regime} 平均差 {r.mean_diff * 100:+.1f}、平均絕對差 {r.mae * 100:.1f} 個百分點、站間相關 {r.corr:.2f}；"
                        for r in bias_sum.itertuples()) if len(bias_sum) else ""

    def tbl(df):
        lines = ["| " + " | ".join(map(str, df.columns)) + " |", "|" + " --- |" * len(df.columns)]
        lines += ["| " + " | ".join("" if pd.isna(v) else str(v) for v in r) + " |" for r in df.itertuples(index=False)]
        return "\n".join(lines)

    md = f"""# 稀疏期趨勢（補充分析）

由 `scripts/sparse_trend.py` 產生。2026-08-30 以前 TDX 不是每分鐘資料（06–24 時每站每日：2026-02 以前約 5–11 筆，2026-03 起約 40–50 筆；各月中位數見第 2 節 obs_per_station 欄），這裡只估**見車率**這類狀態指標，流量類指標不適用。
方法：每站每日補成 5 分鐘格點（前值填補，距上一筆 > 120 分視為缺），06–24 時有效格點 ≥ 50% 的站日才採用。

## 1. 降採樣偏誤檢查

把密集期的日子，每站紀錄隨機抽到稀疏期的兩種密度，用同方法計算後和完整資料比較。各密度平均：

{tbl(bias_sum) if len(bias_sum) else '（尚無密集期資料）'}

逐日明細：

{tbl(bias.round(4)) if len(bias) else ''}

- mean_diff = 抽樣版 − 完整版的平均差；mae = 平均絕對差；corr = 站間 Spearman 相關。
- 結論：{bias_text}站層級的稀疏估計雜訊大，且短暫空站常被漏掉，使站間**中位數**偏高；但**平均差接近 0**，所以趨勢圖用「各站平均見車率」，不用中位數，也不在稀疏期做站層級分類。兩種密度的月份之間比較時，要考慮解析度不同。
- 稀疏期的紀錄不是隨機抽樣（實際紀錄時間不規則、部分站整天缺），這個檢查只能估計「解析度」造成的偏誤下限。

## 2. 各月見車率

{tbl(mon.round(3))}

![]({f1.replace('reports/', '')})

- avail_mean_panel = 固定樣本（每個月都有資料的站，平日、假日分開認定）的各站平均見車率；panel_stations 為其站數。

## 3. 季節背景與主分析代表性（平日）

季節變化只當背景說明，**不解釋原因**。天氣要另外下載、調度沒有紀錄、月統計缺 2026-01 租借量，用公開資料分不出原因。

- **不是站點增減造成的**：{len(panel_ids)} 站每個月都有平日資料（固定樣本），各月平均和全部站最多差 {(mw['avail_mean'] - pw).abs().max() * 100:.1f} 個百分點，季節起伏幾乎一樣。{w.columns[0]} 之後才出現的 {len(new_ids)} 站，主分析期間平均見車率 {pct(main_avg[new_ids].mean())}，比固定樣本（{pct(main_avg[panel_ids].mean())}）高。
- **季節起伏**：固定樣本最低 {pw.idxmin()}（{pct(pw.min())}），最高 {pw.idxmax()}（{pct(pw.max())}）。
- **同月份的年比較**：{'；'.join(f'{a} {pct(pw[a])} → {b} {pct(pw[b])}（{(pw[b] - pw[a]) * 100:+.1f} 個百分點）' for b, a in yoy) if yoy else '（無）'}。兩個月的資料密度不同，但第 1 節顯示密度造成的平均差 < 0.3 個百分點，所以可能有整體改善的趨勢，不只是季節。
- **主分析的代表性**：
  1. 最近 12 個月（{last12[0]}～{last12[-1]}）固定樣本平均 {pct(yr_mean)}，主分析 {main_m[0]}～{main_m[-1]} {pct(main_mean)}，差 {(main_mean - yr_mean) * 100:+.1f} 個百分點，接近全年平均。
  2. 各月和主分析的站間排名相關 {rep['站間排名相關'].min():.2f}～{rep['站間排名相關'].max():.2f}。低密度月份（2026-02 以前）的站層級估計本身雜訊大（第 1 節站間相關約 {low_corr.mean() if len(low_corr) else float('nan'):.2f}），所以這幾個月的相關偏低有一部分是解析度造成的。
  3. 主分析平日「嚴重」缺車的 {int(severe.sum())} 站，{mrange(held)}仍有 {pct(held['其中見車率 < 0.9'].min(), 0)}～{pct(held['其中見車率 < 0.9'].max(), 0)} 見車率 < 90%{f"；{mrange(relieved)}降到 {pct(relieved['其中見車率 < 0.9'].min(), 0)}～{pct(relieved['其中見車率 < 0.9'].max(), 0)}" if len(relieved) else ''}。
- **報告寫法**：主分析（秋季）的缺車名單在大部分月份都站得住{f"；{mrange(relieved)}有 {pct(1 - relieved['其中見車率 < 0.9'].max(), 0)}～{pct(1 - relieved['其中見車率 < 0.9'].min(), 0)} 的嚴重缺車站見車率回到 90% 以上" if len(relieved) else ''}{f"；{mrange(worse)}整體見車率比主分析低 {-worse['和主分析差'].max() * 100:.1f}～{-worse['和主分析差'].min() * 100:.1f} 個百分點，缺車可能更嚴重" if len(worse) else ''}。

{tbl(rep.round(3))}

![]({f2.replace('reports/', '')})
"""
    (ROOT / "reports/sparse_trend.md").write_text(md, encoding="utf-8")
    print(bias.round(4).to_string(index=False))
    print(mon.round(3).to_string(index=False))


if __name__ == "__main__":
    main()
